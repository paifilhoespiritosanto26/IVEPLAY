"""Emulator-only charge preparation. No PIX payload, provider call or wallet mutation."""
import re
import time
from google.cloud import firestore
from firestore_auth import AuthError, ref, digest, account_chain
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard

def prepare_charge(client, offer_id, request_id):
    _guard(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id):
        raise ValueError("Invalid offer")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):
        raise ValueError("Invalid request")
    order_id=digest("panel-sale:"+offer_id+":"+request_id)
    charge_id=digest("sim-panel-charge:"+order_id)
    def public(row):
        return {k:row[k] for k in ("charge_id","order_id","amount_cents","currency","status","expires_at","payment_enabled")}
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        order_ref=ref(client,"sim_panel_sale_orders",order_id)
        order=order_ref.get(transaction=tx).to_dict()
        if not order or order.get("offer_id")!=offer_id or order.get("expires_at",0)<=now or order.get("payment_enabled") is not False:
            raise AuthError("Order unavailable")
        registration=ref(client,"sim_panel_sale_registrations",order_id).get(transaction=tx).to_dict()
        if not registration or registration.get("order_id")!=order_id or registration.get("status")!="pending_payment_simulation" or registration.get("expires_at",0)<=now:
            raise AuthError("Registration unavailable")
        offer=ref(client,"sim_panel_sale_offers",offer_id).get(transaction=tx).to_dict()
        if not offer or offer.get("active") is not True or offer.get("seller_id")!=order["seller_id"]:
            raise AuthError("Offer unavailable")
        seller=order["seller_id"]
        chain=account_chain(client,tx,seller,now)
        if not can_create_panel(chain[seller]["role"],order["role"]):
            raise AuthError("Forbidden")
        days=order["days"]
        if days is not None and any(a.get("expires_at") is not None and now+days*86400>a["expires_at"] for a in chain.values()):
            raise AuthError("Panel exceeds superior validity")
        amount=order["price_cents"]
        if type(amount) is not int or not 1<=amount<=100000000 or order.get("currency")!="BRL":
            raise ValueError("Invalid charge amount")
        charge_ref=ref(client,"sim_panel_sale_charges",charge_id)
        existing=charge_ref.get(transaction=tx).to_dict()
        if existing:
            if order.get("status")!="charge_prepared_simulation" or existing.get("seller_id")!=seller or existing.get("amount_cents")!=amount or existing.get("order_id")!=order_id or existing.get("status")!="unpaid_simulation":
                raise AuthError("Charge conflict")
            return public(existing)
        if order.get("status")!="registration_staged_simulation":
            raise AuthError("Order unavailable")
        row={"charge_id":charge_id,"order_id":order_id,"seller_id":seller,
             "amount_cents":amount,"currency":"BRL","status":"unpaid_simulation",
             "created_at":now,"expires_at":order["expires_at"],"payment_enabled":False}
        tx.create(charge_ref,row)
        tx.update(order_ref,{"status":"charge_prepared_simulation","charge_id":charge_id})
        return public(row)
    return apply(client.transaction())

def charge_status(client, offer_id, request_id):
    """Read only, using the buyer's random request secret, never a public charge ID."""
    _guard(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id):
        raise ValueError("Invalid offer")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):
        raise ValueError("Invalid request")
    order_id=digest("panel-sale:"+offer_id+":"+request_id)
    charge_id=digest("sim-panel-charge:"+order_id)
    @firestore.transactional
    def read(tx):
        order=ref(client,"sim_panel_sale_orders",order_id).get(transaction=tx).to_dict()
        charge=ref(client,"sim_panel_sale_charges",charge_id).get(transaction=tx).to_dict()
        if not order or not charge or order.get("offer_id")!=offer_id or order.get("charge_id")!=charge_id or charge.get("order_id")!=order_id or order.get("seller_id")!=charge.get("seller_id") or order.get("price_cents")!=charge.get("amount_cents") or order.get("currency")!="BRL" or charge.get("currency")!="BRL" or order.get("payment_enabled") is not False or charge.get("payment_enabled") is not False:
            raise AuthError("Charge unavailable")
        if charge.get("status")=="paid_simulation" and order.get("status")=="paid_simulation":
            status="pending_email_simulation" if order.get("fulfillment_status")=="pending_email" else "paid_simulation"
            if order.get("fulfillment_status")=="active_simulation":
                account=ref(client,"accounts",order["account_id"]).get(transaction=tx).to_dict()
                if account and account.get("source")=="panel_sale_simulation" and account.get("email_verified") is True and account.get("parent_id")==order["seller_id"] and account.get("role")==order["role"]:
                    try:
                        account_chain(client,tx,order["account_id"],int(time.time()))
                        status="active_simulation"
                    except AuthError:
                        status="access_unavailable_simulation"
                else:
                    status="access_unavailable_simulation"
        elif charge.get("status")=="unpaid_simulation" and order.get("status")=="charge_prepared_simulation":
            status="expired_simulation" if min(order["expires_at"],charge["expires_at"])<=int(time.time()) else "unpaid_simulation"
        else:
            raise AuthError("Charge unavailable")
        return {"charge_id":charge_id,"order_id":order_id,"amount_cents":charge["amount_cents"],"currency":"BRL","status":status,"payment_enabled":False}
    return read(client.transaction())
