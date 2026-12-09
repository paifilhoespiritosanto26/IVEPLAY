"""Internal test fixture confirmation only. Never expose as a public payment webhook."""
import re
import time
from google.cloud import firestore
from firestore_auth import ref, digest, AuthError
from firestore_wallet_simulation import _guard

def confirm_fixture_payment(client, charge_id, amount_cents, currency, event_id):
    _guard(client)
    if not isinstance(charge_id,str) or not re.fullmatch(r"[a-f0-9]{64}",charge_id):
        raise ValueError("Invalid charge")
    if not isinstance(event_id,str) or not re.fullmatch(r"fixture_[A-Za-z0-9_-]{1,80}",event_id):
        raise ValueError("Only synthetic events accepted")
    if type(amount_cents) is not int or not 1<=amount_cents<=100000000 or currency!="BRL":
        raise ValueError("Invalid payment")
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        charge_ref=ref(client,"sim_panel_sale_charges",charge_id)
        charge=charge_ref.get(transaction=tx).to_dict()
        if not charge or charge.get("payment_enabled") is not False or charge.get("amount_cents")!=amount_cents or charge.get("currency")!=currency:
            raise AuthError("Charge mismatch")
        order_id=charge["order_id"]
        order_ref=ref(client,"sim_panel_sale_orders",order_id)
        order=order_ref.get(transaction=tx).to_dict()
        if not order or order.get("charge_id")!=charge_id or order.get("seller_id")!=charge["seller_id"] or order.get("price_cents")!=amount_cents or order.get("currency")!=currency or order.get("payment_enabled") is not False:
            raise AuthError("Order mismatch")
        event_ref=ref(client,"sim_panel_sale_payment_events",digest(event_id))
        existing=event_ref.get(transaction=tx).to_dict()
        result={"charge_id":charge_id,"order_id":order_id,"status":"paid_simulation","payment_enabled":False,"account_created":False,"wallet_credited":False}
        if existing:
            if existing.get("charge_id")!=charge_id or existing.get("amount_cents")!=amount_cents or existing.get("currency")!=currency or charge.get("status")!="paid_simulation" or order.get("status")!="paid_simulation":
                raise AuthError("Event conflict")
            return result
        if charge.get("status")!="unpaid_simulation" or order.get("status")!="charge_prepared_simulation" or min(charge["expires_at"],order["expires_at"])<=now:
            raise AuthError("Charge unavailable")
        registration=ref(client,"sim_panel_sale_registrations",order_id).get(transaction=tx).to_dict()
        if not registration or registration.get("order_id")!=order_id or registration.get("status")!="pending_payment_simulation" or registration.get("expires_at",0)<=now:
            raise AuthError("Registration unavailable")
        tx.create(event_ref,{"charge_id":charge_id,"order_id":order_id,"amount_cents":amount_cents,"currency":currency,"source":"synthetic_fixture","created_at":now})
        tx.update(charge_ref,{"status":"paid_simulation","paid_at":now})
        tx.update(order_ref,{"status":"paid_simulation","paid_at":now})
        return result
    return apply(client.transaction())
