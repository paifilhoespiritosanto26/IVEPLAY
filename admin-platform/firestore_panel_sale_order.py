"""Simulated commercial orders; no account, credit, PIX or payment creation."""
import re
import time
from google.cloud import firestore
from firestore_auth import AuthError, ref, account_chain, digest
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard

def create_order(client, offer_id, request_id):
    _guard(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id):
        raise ValueError("Invalid offer")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):
        raise ValueError("Invalid request")
    order_id = digest("panel-sale:"+offer_id+":"+request_id)
    def public(row):
        return {k:row[k] for k in ("order_id","offer_id","role","mode","days","price_cents","currency","status","expires_at","payment_enabled")}
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        order_ref=ref(client,"sim_panel_sale_orders",order_id)
        existing=order_ref.get(transaction=tx).to_dict()
        if existing:
            return public(existing)
        offer=ref(client,"sim_panel_sale_offers",offer_id).get(transaction=tx).to_dict()
        if not offer or offer.get("active") is not True:
            raise AuthError("Offer unavailable")
        seller=offer["seller_id"]
        chain=account_chain(client,tx,seller,now)
        if not can_create_panel(chain[seller]["role"],offer["role"]):
            raise AuthError("Offer unavailable")
        from resale_prices import validate_offer
        validate_offer(chain[seller]["role"],offer["role"],offer["mode"],offer["days"],offer["price_cents"])
        days=offer["days"]
        if days is not None and any(a.get("expires_at") is not None and now+days*86400>a["expires_at"] for a in chain.values()):
            raise AuthError("Offer exceeds superior validity")
        price=offer["price_cents"]
        if type(price) is not int or not 1<=price<=100000000:
            raise ValueError("Invalid offer price")
        row={"order_id":order_id,"offer_id":offer_id,"seller_id":seller,
             "role":offer["role"],"mode":offer["mode"],"days":days,
             "price_cents":price,"currency":"BRL","status":"awaiting_payment_simulation",
             "created_at":now,"expires_at":now+1800,"payment_enabled":False}
        tx.create(order_ref,row)
        return public(row)
    return apply(client.transaction())
