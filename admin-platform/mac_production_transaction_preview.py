"""Emulator-only rehearsal of an atomic commercial MAC fulfillment.

Production-shaped fixtures only. No Asaas requests, real balances, or HTTP
routes. Do not remove the emulator guard to publish this rehearsal.
"""
import hashlib
import re
from google.cloud import firestore
from firestore_auth import account_chain, ref
from firestore_wallet_simulation import _guard
from mac_license_transition_preflight import (
    MacTransitionError, validate_mac_provider_payment, preflight_mac_transition,
)
from mac_production_ledger_plan import plan_production_mac_ledger


def rehearse_mac_fulfillment(client, order_id, payment, now):
    _guard(client)
    if (not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{64}", order_id)
            or type(now) is not int or now <= 0):
        raise MacTransitionError("Invalid rehearsal request")
    order_ref = ref(client, "preview_mac_orders", order_id)

    @firestore.transactional
    def apply(tx):
        order = order_ref.get(transaction=tx).to_dict() or {}
        if order.get("order_id") != order_id or order.get("status") not in ("payment_bound", "fulfilled"):
            raise MacTransitionError("Order not available")
        validated, receipt = validate_mac_provider_payment(payment, order)
        seller, ident, pid = (validated[k] for k in ("seller_id", "installation_id", "payment_id"))
        key = hashlib.sha256(("mac-production:" + pid).encode()).hexdigest()
        index = ref(client, "preview_mac_payment_index", pid).get(transaction=tx).to_dict() or {}
        if index != {"order_id": order_id}:
            raise MacTransitionError("Payment index mismatch")
        deposit_ref = ref(client, "preview_mac_deposits", pid)
        receipt_ref = ref(client, "preview_mac_receipts", pid)
        event_ref = ref(client, "preview_mac_events", key)
        sale_ref = ref(client, "preview_mac_sales", key)
        deposit = deposit_ref.get(transaction=tx).to_dict()
        saved = receipt_ref.get(transaction=tx).to_dict()
        event = event_ref.get(transaction=tx).to_dict()
        sale = sale_ref.get(transaction=tx).to_dict()
        verified_order = dict(order, status="payment_verified")
        if order["status"] == "fulfilled":
            if not all(isinstance(x, dict) for x in (deposit, saved, event, sale)):
                raise MacTransitionError("Incomplete prior fulfillment")
            committed = dict(receipt, access_granted=True, wallet_credited=True)
            if (any(saved.get(k) != v for k, v in committed.items())
                    or order.get("fulfillment_id") != key
                    or deposit.get("fulfillment_id") != key
                    or deposit.get("seller_id") != seller
                    or deposit.get("payment_id") != pid
                    or deposit.get("order_id") != order_id
                    or deposit.get("amount_cents") != receipt["net_cents"]
                    or sale.get("event_id") != key
                    or sale.get("seller_id") != seller
                    or sale.get("installation_id") != ident
                    or type(event.get("expires_at")) is not int
                    or order.get("fulfilled_expires_at") != event["expires_at"]):
                raise MacTransitionError("Conflicting prior fulfillment")
            preflight_mac_transition(validated, verified_order, saved, event)
            return {"replayed": True, "expires_at": event["expires_at"]}
        if any(x is not None for x in (deposit, saved, event, sale)):
            raise MacTransitionError("Unexpected existing fulfillment")
        chain = account_chain(client, tx, seller, now)
        if any(x.get("source") == "hosted_panel_sandbox_login" for x in chain.values()):
            raise MacTransitionError("Synthetic panel unavailable")
        device_ref = ref(client, "installations", ident)
        credits_ref = ref(client, "credit_wallets", seller)
        wallet_ref = ref(client, "preview_mac_wallets", seller)
        pending_ref = ref(client, "preview_mac_pending", ident)
        device = device_ref.get(transaction=tx).to_dict()
        credits = credits_ref.get(transaction=tx).to_dict()
        wallet = wallet_ref.get(transaction=tx).to_dict()
        pending = pending_ref.get(transaction=tx).to_dict()
        plan = plan_production_mac_ledger(validated, verified_order, receipt, device,
                                         chain[seller], credits, pending, wallet, deposit, now)
        tx.update(device_ref, plan["device_update"])
        if plan["credit_wallet_update"]:
            tx.update(credits_ref, plan["credit_wallet_update"])
        tx.update(wallet_ref, plan["seller_wallet_update"])
        tx.create(deposit_ref, plan["deposit"])
        tx.create(receipt_ref, dict(receipt, access_granted=True, wallet_credited=True))
        tx.create(event_ref, dict(plan["credit_event"], **validated, order_id=order_id))
        tx.create(sale_ref, plan["sale"])
        tx.update(order_ref, {"status": "fulfilled", "fulfillment_id": key,
                              "fulfilled_expires_at": plan["device_update"]["expires_at"]})
        tx.delete(pending_ref)
        return {"replayed": False, "expires_at": plan["device_update"]["expires_at"]}

    return apply(client.transaction())
