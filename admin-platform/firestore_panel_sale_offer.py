"""Panel-sale offers: emulator or explicitly enabled hosted checkout preview."""
import os
from resale_prices import validate_offer
import secrets
import time
import re
from google.cloud import firestore
from firestore_auth import AuthError, ref, session_actor, account_chain
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard

def offer_collection(client):
    # Hosted previews have their own collection, never the simulation wallet.
    if (os.environ.get("IVEPLAY_HOSTED_PANEL_OFFER_PREVIEW")=="yes"
            and os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW")=="yes"
            and not os.environ.get("FIRESTORE_EMULATOR_HOST")
            and client.project=="iveplay"
            and getattr(client,"_database_string",None)=="projects/iveplay/databases/(default)"):
        from firestore_private_preflight import verify_private_database
        verify_private_database(client, panel_only=True)
        return "hosted_panel_offer_previews"
    _guard(client)
    return "sim_panel_sale_offers"

def create_offer(client, token, role, mode, days, price_cents):
    collection=offer_collection(client)
    if role not in ("chef_master", "ultra_master", "master_revenda"):
        raise ValueError("Invalid panel role")
    if mode not in ("monthly", "credits"):
        raise ValueError("Invalid plan")
    if mode == "monthly":
        if type(days) is not int or not 1 <= days <= 31:
            raise ValueError("Invalid validity")
    elif days is not None:
        raise ValueError("Credit plan must not have monthly expiry")
    if type(price_cents) is not int or not 1 <= price_cents <= 100_000_000:
        raise ValueError("Invalid offer price")
    offer_id = secrets.token_urlsafe(24)
    @firestore.transactional
    def apply(tx):
        now = int(time.time())
        ident, actor = session_actor(client, tx, token, now)
        if not can_create_panel(actor["role"], role):
            raise AuthError("Panel sale forbidden")
        validate_offer(actor["role"],role,mode,days,price_cents)
        if days is not None and actor.get("expires_at") is not None and now + days*86400 > actor["expires_at"]:
            raise AuthError("Panel exceeds superior validity")
        tx.create(ref(client, collection, offer_id), {
            "seller_id": ident, "role": role, "mode": mode, "days": days,
            "price_cents": price_cents, "active": True, "created_at": now})
        return {"offer_id": offer_id, "mode": "simulation", "payment_enabled": False}
    return apply(client.transaction())

def public_offer(client, offer_id):
    collection=offer_collection(client)
    if not isinstance(offer_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}", offer_id):
        raise ValueError("Invalid offer")
    @firestore.transactional
    def read(tx):
        now = int(time.time())
        row = ref(client, collection, offer_id).get(transaction=tx).to_dict()
        if not row or not row.get("active"):
            raise AuthError("Offer unavailable")
        seller = row["seller_id"]
        actor = account_chain(client, tx, seller, now)[seller]
        if not can_create_panel(actor["role"], row["role"]):
            raise AuthError("Offer unavailable")
        validate_offer(actor["role"],row["role"],row["mode"],row["days"],row["price_cents"])
        if row["days"] is not None and actor.get("expires_at") is not None and now + row["days"]*86400 > actor["expires_at"]:
            raise AuthError("Offer unavailable")
        return {**{key: row[key] for key in ("role", "mode", "days", "price_cents")},
                "offer_id": offer_id, "currency": "BRL", "payment_enabled": False,
                "environment": "simulation", **({"preview_only":True} if collection=="hosted_panel_offer_previews" else {})}
    return read(client.transaction())

def list_seller_offers(client, token):
    from google.cloud.firestore_v1.base_query import FieldFilter
    collection=offer_collection(client)
    @firestore.transactional
    def read(tx):
        ident,actor=session_actor(client,tx,token,int(time.time()))
        if not any(can_create_panel(actor["role"],role) for role in ("chef_master","ultra_master","master_revenda")):
            raise AuthError("Panel sale forbidden")
        query=client.collection(collection).where(filter=FieldFilter("seller_id","==",ident))
        if collection=="sim_panel_sale_offers":
            query=query.order_by("created_at",direction=firestore.Query.DESCENDING)
        query=query.limit(101)
        rows=[]
        for doc in query.stream(transaction=tx):
            row=doc.to_dict()
            if row.get("seller_id")!=ident:
                continue
            rows.append({"offer_id":doc.id,**{k:row[k] for k in ("role","mode","days","price_cents","active","created_at")}})
        rows.sort(key=lambda r:r["created_at"],reverse=True)
        return {"offers":rows[:100],"truncated":len(rows)>100,"mode":"simulation","payment_enabled":False}
    return read(client.transaction())

def deactivate_offer(client, token, offer_id):
    collection=offer_collection(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id):
        raise ValueError("Invalid offer")
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        ident,actor=session_actor(client,tx,token,now)
        target=ref(client,collection,offer_id)
        row=target.get(transaction=tx).to_dict()
        if not row or row.get("seller_id")!=ident or not can_create_panel(actor["role"],row["role"]):
            raise AuthError("Offer unavailable")
        if row.get("active") is True:
            tx.update(target,{"active":False,"deactivated_at":now})
        return {"offer_id":offer_id,"active":False,"mode":"simulation","payment_enabled":False}
    return apply(client.transaction())
