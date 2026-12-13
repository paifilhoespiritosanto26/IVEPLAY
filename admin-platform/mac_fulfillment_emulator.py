"""Atomic MAC fulfillment rehearsal: synthetic fixtures, disposable emulator only.

Never import into hosted routes. Production-shaped fixtures exercise validation,
but no real provider payment, wallet or device is accessible here.
"""
import hashlib
import re
import time
from google.cloud import firestore
from firestore_wallet_simulation import _guard
from firestore_auth import account_chain
from mac_license_transition_preflight import (
    MacTransitionError, validate_mac_provider_payment, plan_mac_fulfillment,
)


def rehearse_mac_fulfillment(client, order_id, fixture_payment):
    _guard(client)
    if (not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{64}", order_id)
            or not isinstance(fixture_payment, dict)
            or not isinstance(fixture_payment.get("id"), str)
            or not fixture_payment["id"].startswith("pay_fixture_")):
        raise MacTransitionError("Synthetic MAC fixture required")
    def ref(collection, key):
        return client.collection(collection).document(key)
    order_ref = ref("mac_fulfillment_fixtures", order_id)
    now = int(time.time())

    @firestore.transactional
    def apply(tx):
        order = order_ref.get(transaction=tx).to_dict() or {}
        if order.get("fixture_only") is not True or order.get("order_id") != order_id:
            raise MacTransitionError("Missing synthetic order")
        validated, receipt = validate_mac_provider_payment(fixture_payment, order)
        payment = validated["payment_id"]
        seller, ident = validated["seller_id"], validated["installation_id"]
        request_id = hashlib.sha256(("mac-production:" + payment).encode()).hexdigest()
        event_ref = ref("credit_events", request_id)
        sale_ref = ref("activation_sales", request_id)
        deposit_ref = ref("sim_sale_deposits", payment)
        event = event_ref.get(transaction=tx).to_dict()
        sale = sale_ref.get(transaction=tx).to_dict()
        deposit = deposit_ref.get(transaction=tx).to_dict()
        evidence = {"seller": seller, "amount": receipt["net_cents"],
                    "environment": "simulation", "source": "mac_fixture",
                    "order_id": order_id, "gross_cents": receipt["gross_cents"],
                    "provider_fee_cents": receipt["provider_fee_cents"]}
        if order.get("status") == "fulfilled_fixture":
            if (not event or not sale or not deposit
                    or order.get("fulfillment_id") != request_id
                    or event.get("fixture_order_id") != order_id
                    or event.get("installation_id") != ident
                    or sale.get("seller_id") != seller
                    or sale.get("installation_id") != ident
                    or any(deposit.get(k) != v for k, v in evidence.items())):
                raise MacTransitionError("Inconsistent fixture replay")
            return {"replayed": True, "expires_at": event["expires_at"],
                    "real_funds_moved": False}
        if order.get("status") != "payment_verified" or any(x is not None for x in (event,sale,deposit)):
            raise MacTransitionError("Fixture fulfillment conflict")
        account = account_chain(client, tx, seller, now)[seller]
        device_ref = ref("installations", ident)
        credit_ref = ref("credit_wallets", seller)
        wallet_ref = ref("sim_wallets", seller)
        device = device_ref.get(transaction=tx).to_dict() or {}
        credits = credit_ref.get(transaction=tx).to_dict() or {}
        pending = ref("activation_order_pending", ident).get(transaction=tx).to_dict() or {}
        wallet = wallet_ref.get(transaction=tx).to_dict() or {}
        available, reserved = wallet.get("available",0), wallet.get("reserved",0)
        if any(type(v) is not int or v < 0 for v in (available,reserved)):
            raise MacTransitionError("Invalid simulated wallet")
        plan = plan_mac_fulfillment(validated, order, receipt, device, account,
                                    credits, pending, now)
        # All reads precede writes; a conflict retries the whole transaction.
        tx.update(device_ref, plan["device_update"])
        if plan["credit_wallet_update"]:
            tx.update(credit_ref, plan["credit_wallet_update"])
        tx.create(event_ref, dict(plan["credit_event"], fixture_order_id=order_id))
        tx.create(sale_ref, plan["sale"])
        tx.set(wallet_ref, {"available": available+evidence["amount"], "reserved": reserved}, merge=True)
        tx.create(deposit_ref, dict(evidence, created_at=now))
        tx.update(order_ref, {"status":"fulfilled_fixture", "fulfillment_id":request_id})
        return {"replayed":False, "expires_at":plan["device_update"]["expires_at"],
                "real_funds_moved":False}
    return apply(client.transaction())
