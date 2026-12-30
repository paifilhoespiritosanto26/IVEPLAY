"""Emulator-only buyer registration; never creates an active account."""
import re
import time
from google.cloud import firestore
from werkzeug.security import generate_password_hash
from firestore_auth import AuthError, ref, digest, username_key, require_password, account_chain
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard

def validate_buyer(full_name, email, whatsapp, username, password, confirm_password):
    """Validate the six buyer fields without storing credentials or creating an account."""
    if not isinstance(full_name,str) or not 2<=len(full_name.strip())<=120:
        raise ValueError("Invalid name")
    if not isinstance(email,str) or len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
        raise ValueError("Invalid email")
    if not isinstance(whatsapp,str) or (not re.fullmatch(r"\+?[0-9 ()-]{10,25}",whatsapp.strip()) or not 10<=len(re.sub(r"\D","",whatsapp))<=15):
        raise ValueError("Invalid WhatsApp")
    key=username_key(username)
    require_password(password,6)
    if not password.strip() or password!=confirm_password:
        raise ValueError("Passwords do not match")
    return key

def stage_registration(client, offer_id, request_id, full_name, email, whatsapp, username, password, confirm_password):
    _guard(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id):
        raise ValueError("Invalid offer")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id):
        raise ValueError("Invalid request")
    key=validate_buyer(full_name, email, whatsapp, username, password, confirm_password)
    hashed=generate_password_hash(password)
    order_id=digest("panel-sale:"+offer_id+":"+request_id)
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        order_ref=ref(client,"sim_panel_sale_orders",order_id)
        order=order_ref.get(transaction=tx).to_dict()
        if not order or order.get("offer_id")!=offer_id or order.get("expires_at",0)<=now or order.get("status")!="awaiting_payment_simulation" or order.get("payment_enabled") is not False:
            raise AuthError("Order unavailable")
        registration=ref(client,"sim_panel_sale_registrations",order_id)
        if registration.get(transaction=tx).exists:
            raise AuthError("Registration already staged")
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
        if ref(client,"usernames",key).get(transaction=tx).exists or ref(client,"account_emails",digest(email.lower())).get(transaction=tx).exists:
            raise AuthError("Account identifier unavailable")
        tx.create(registration,{"order_id":order_id,"full_name":full_name.strip(),"email":email.lower(),
                   "whatsapp":re.sub(r"\D","",whatsapp),"username":username,"password_hash":hashed,
                   "email_verified":False,"status":"pending_payment_simulation","expires_at":order["expires_at"]})
        tx.update(order_ref,{"status":"registration_staged_simulation"})
        return {"order_id":order_id,"status":"registration_staged_simulation","payment_enabled":False,"account_created":False}
    return apply(client.transaction())
