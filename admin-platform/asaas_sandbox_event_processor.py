"""Reconcile explicitly provisioned sandbox orders; never grant access or credit wallets."""
import hashlib
import os
import re
import time
from google.cloud import firestore
import firestore_auth as auth
from asaas_payment_reconciliation import verify_received

def reconcile_event(client, event_key):
    if os.environ.get("ASAAS_ENVIRONMENT") != "sandbox" or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") != "yes":
        return {"status": "disabled"}
    if not isinstance(event_key, str) or not re.fullmatch(r"[0-9a-f]{64}", event_key):
        raise ValueError("Invalid event key")
    event_ref = client.collection("asaas_sandbox_inbox").document(event_key)
    event = event_ref.get().to_dict() or {}
    if event.get("environment") != "sandbox" or event.get("event") != "PAYMENT_RECEIVED":
        return {"status": "ignored"}
    if event.get("status") == "verified_sandbox":
        return {"status": "already_verified"}
    if event.get("status") != "pending_verification":
        return {"status": "ignored"}
    payment_id = event.get("payment_id")
    if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id):
        raise ValueError("Invalid payment identifier")
    # This binding must be created by a trusted sandbox charge workflow, not by the webhook.
    binding_ref = client.collection("private_asaas_sandbox_bindings").document(payment_id)
    binding = binding_ref.get().to_dict() or {}
    if binding.get("environment") != "sandbox" or binding.get("purpose") != "panel_sale_test":
        if binding:
            return {"status": "unmatched"}
        if os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_EVIDENCE_ENABLED") == "yes":
            index = auth.ref(client, "private_asaas_mac_payment_ids", payment_id)
            indexed = index.get().to_dict() or {}
            if indexed:
                return _reconcile_mac_event(client, event_ref, event, payment_id, index, indexed)
        return _reconcile_hosted_offer(client, event_ref, event, payment_id)
    seller = binding.get("seller_id")
    if not isinstance(seller, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller):
        return {"status": "unmatched"}
    expected = {"expected_reference":binding.get("external_reference"),
                "expected_customer":binding.get("customer_id"),
                "expected_cents":binding.get("amount_cents")}
    if "billing_type" in binding:
        if binding["billing_type"] not in ("PIX", "BOLETO"):
            return {"status": "unmatched"}
        expected["expected_billing_type"] = binding["billing_type"]
    if not verify_received(payment_id, **expected):
        return {"status": "not_verified"}
    notice_id = hashlib.sha256(("asaas-sandbox:" + payment_id).encode()).hexdigest()

    @firestore.transactional
    def finalize(tx):
        current = event_ref.get(transaction=tx).to_dict() or {}
        current_binding = binding_ref.get(transaction=tx).to_dict() or {}
        if current.get("status") == "verified_sandbox":
            return {"status": "already_verified"}
        if current != event or current_binding != binding:
            return {"status": "changed_retry"}
        now = int(time.time())
        auth.account_chain(client, tx, seller, now)
        evidence_ref = evidence = prior_evidence = None
        if binding.get("billing_type") == "PIX":
            from asaas_sandbox_payment_evidence import build_evidence, request_key
            try:
                order = client.collection("private_asaas_test_charge_requests").document(request_key(binding)).get(transaction=tx).to_dict() or {}
                evidence = build_evidence(payment_id, binding, order)
            except ValueError:
                return {"status": "unmatched"}
            evidence_ref = client.collection("private_asaas_sandbox_payment_evidence").document(payment_id)
            prior_evidence = evidence_ref.get(transaction=tx).to_dict()
            if prior_evidence is not None and (any(prior_evidence.get(k)!=v for k,v in evidence.items())
                    or type(prior_evidence.get("verified_at")) is not int or prior_evidence["verified_at"]<=0):
                return {"status":"unmatched"}
        notice = client.collection("notification_inboxes").document(seller).collection("items").document(notice_id)
        existing = notice.get(transaction=tx).to_dict()
        if evidence_ref is not None and prior_evidence is None:
            tx.create(evidence_ref,{**evidence,"verified_at":now})
        if not existing:
            tx.create(notice, {"title": "Pagamento de teste confirmado",
                               "body": "Sandbox Asaas: nenhum valor real foi recebido ou creditado.",
                               "category": "sales", "created_at": now, "read": False,
                               "push_pending": False, "environment": "sandbox"})
        tx.update(event_ref, {"status": "verified_sandbox", "verified_at": now})
        return {"status": "verified_sandbox", "notice_created": not bool(existing)}
    result = finalize(client.transaction())
    return _push_verified_notice(client, seller, event_ref, result)

def _push_verified_notice(client, seller, event_ref, result):
    # Send outside the transaction, only when this invocation created the notice.
    # The durable inbox is authoritative; never retry an ambiguous push automatically.
    if result.get("notice_created") and os.environ.get("IVEPLAY_ASAAS_SANDBOX_PUSH") == "yes":
        from notification_fcm import send_notice
        try:
            delivery = send_notice(client, seller, "sales", notice_kind="sandbox_payment")
            result["push_accepted"] = delivery.get("sent", 0)
            result["push_diagnostics"] = delivery.get("diagnostics", {})
            result["push_enabled"] = delivery.get("enabled", False)
        except Exception:
            # A push failure must not undo verified payment or trigger financial action.
            result["push_accepted"] = 0
            result["push_error"] = True
    elif result.get("notice_created"):
        result["push_enabled"] = False
    if result.get("notice_created"):
        event_ref.update({"push_result": {k: v for k, v in result.items() if k.startswith("push_")}})
    return result

def _reconcile_hosted_offer(client, event_ref, event, payment_id):
    """Update only the hosted Sandbox preview using independent provider evidence."""
    if os.environ.get("IVEPLAY_HOSTED_PANEL_SANDBOX_ENABLED") != "yes":
        return {"status": "unmatched"}
    from asaas_hosted_panel_preview import config
    from asaas_payment_reconciliation import ReconciliationError, retrieve_payment
    from asaas_mac_checkout import verified_net_cents
    from firestore_permissions import can_create_panel
    index = auth.ref(client, "hosted_panel_sandbox_payment_ids", payment_id)
    indexed = index.get().to_dict() or {}
    offer_id = indexed.get("offer_id")
    if not isinstance(offer_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", offer_id):
        return {"status": "unmatched"}
    _, customer = config(client)
    binding_ref = auth.ref(client, "hosted_panel_sandbox_bindings", offer_id)
    binding = binding_ref.get().to_dict() or {}
    amount = binding.get("amount_cents")
    seller = binding.get("seller_id")
    if (binding.get("status") != "bound" or binding.get("payment_id") != payment_id
            or binding.get("offer_id") != offer_id or binding.get("environment") != "sandbox"
            or binding.get("billing_type") != "PIX" or binding.get("customer_id") != customer
            or binding.get("external_reference") != "iveplay-hosted-panel-" + offer_id
            or type(amount) is not int or not 500 <= amount <= 10000
            or not isinstance(seller, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller)):
        return {"status": "unmatched"}
    try:
        amounts = verified_net_cents(retrieve_payment(payment_id), payment_id, binding)
    except ReconciliationError:
        return {"status": "not_verified"}
    result = {"offer_id": offer_id, "environment": "sandbox", "amount_cents": amount,
              "payment_enabled": False, "access_granted": False, "wallet_credited": False,
              "status": "received_sandbox", **amounts}
    evidence = {**result, "payment_id": payment_id, "seller_id": seller}
    receipt = auth.ref(client, "hosted_panel_sandbox_receipts", offer_id)
    view = auth.ref(client, "hosted_panel_sandbox_views", offer_id)
    offer_ref = auth.ref(client, "hosted_panel_offer_previews", offer_id)

    @firestore.transactional
    def finalize(tx):
        current = event_ref.get(transaction=tx).to_dict() or {}
        if current.get("status") == "verified_sandbox":
            return {"status": "already_verified"}
        if (current != event or index.get(transaction=tx).to_dict() != indexed
                or binding_ref.get(transaction=tx).to_dict() != binding):
            return {"status": "changed_retry"}
        offer = offer_ref.get(transaction=tx).to_dict() or {}
        if (offer.get("active") is not True or offer.get("seller_id") != seller
                or offer.get("price_cents") != amount
                or any(offer.get(k) != binding.get(k) for k in ("role", "mode", "days"))):
            return {"status": "unmatched"}
        now = int(time.time())
        chain = auth.account_chain(client, tx, seller, now)
        actor = chain[seller]
        if actor.get("role") != "super_admin" or not can_create_panel(actor["role"], offer["role"]):
            return {"status": "unmatched"}
        old = receipt.get(transaction=tx).to_dict()
        if old is not None and any(old.get(k) != v for k, v in evidence.items()):
            return {"status": "unmatched"}
        if old is None:
            tx.create(receipt, {**evidence, "verified_at": now})
        tx.set(view, {**result, "updated_at": now})
        tx.update(event_ref, {"status": "verified_sandbox", "verified_at": now})
        return {"status": "verified_sandbox", "hosted_preview_updated": True}
    return finalize(client.transaction())


def _reconcile_mac_event(client, event_ref, event, payment_id, index, indexed):
    """Hosted synthetic MAC evidence and seller notification only."""
    from asaas_mac_checkout import record_mac_sandbox_receipt
    from asaas_payment_reconciliation import ReconciliationError
    from firestore_devices import _mac_browser_checkout_scope, DeviceError
    order_id = indexed.get("order_id")
    if not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{64}", order_id):
        return {"status": "unmatched"}
    binding_ref = auth.ref(client, "private_asaas_mac_orders", order_id)
    binding = binding_ref.get().to_dict() or {}
    seller, ident = binding.get("seller_id"), binding.get("installation_id")
    if (binding.get("payment_id") != payment_id
            or not isinstance(seller, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller)
            or not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident)):
        return {"status": "unmatched"}
    try:
        if _mac_browser_checkout_scope(client) != ident:
            return {"status": "unmatched"}
        @firestore.transactional
        def scope(tx):
            _mac_browser_checkout_scope(client, tx, ident)
            if (index.get(transaction=tx).to_dict() != indexed
                    or binding_ref.get(transaction=tx).to_dict() != binding):
                raise ReconciliationError("MAC event binding changed")
        scope(client.transaction())
        evidence = record_mac_sandbox_receipt(client, order_id=order_id)
    except (DeviceError, ReconciliationError):
        return {"status": "not_verified"}
    if (evidence.get("payment_id") != payment_id or evidence.get("seller_id") != seller
            or evidence.get("installation_id") != ident or evidence.get("order_id") != order_id
            or evidence.get("access_granted") is not False or evidence.get("wallet_credited") is not False):
        return {"status": "unmatched"}
    notice_id = hashlib.sha256(("asaas-mac-sandbox:" + payment_id).encode()).hexdigest()
    notice = client.collection("notification_inboxes").document(seller).collection("items").document(notice_id)
    receipt = auth.ref(client, "private_asaas_mac_receipts", payment_id)

    @firestore.transactional
    def finalize(tx):
        current = event_ref.get(transaction=tx).to_dict() or {}
        if current.get("status") == "verified_sandbox":
            return {"status": "already_verified"}
        _mac_browser_checkout_scope(client, tx, ident)
        if (current != event or index.get(transaction=tx).to_dict() != indexed
                or binding_ref.get(transaction=tx).to_dict() != binding):
            return {"status": "changed_retry"}
        recorded = receipt.get(transaction=tx).to_dict() or {}
        if any(recorded.get(k) != v for k, v in evidence.items() if k != "replayed"):
            return {"status": "not_verified"}
        now = int(time.time())
        auth.account_chain(client, tx, seller, now)
        existing = notice.get(transaction=tx).to_dict()
        if not existing:
            tx.create(notice, {"title": "Pagamento MAC de teste confirmado",
                               "body": "PIX Sandbox confirmado. Nenhuma licença real ou saldo real foi liberado.",
                               "category": "sales", "created_at": now, "read": False,
                               "push_pending": False, "environment": "sandbox"})
        tx.update(event_ref, {"status": "verified_sandbox", "verified_at": now, "purpose": "mac_checkout_test"})
        return {"status": "verified_sandbox", "notice_created": not bool(existing)}
    return _push_verified_notice(client, seller, event_ref, finalize(client.transaction()))
