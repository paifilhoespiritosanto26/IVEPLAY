"""Firestore authentication and reseller account pilot. No live HTTP routes yet."""
import hashlib
import re
import secrets
import time
import uuid
from google.cloud import firestore
from werkzeug.security import generate_password_hash, check_password_hash

class AuthError(Exception):
    pass

from firestore_permissions import ROLES, can_create_panel, valid_parent, FOUNDER, can_manage_panel
SESSION_SECONDS = 8 * 3600
REMEMBER_SECONDS = 30 * 86400

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def username_key(username):
    if not isinstance(username,str) or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,80}",username):
        raise AuthError("Invalid username")
    return digest(username.lower())

PANEL_PASSWORD_MIN = 8

def require_password(password, minimum=PANEL_PASSWORD_MIN):
    if not isinstance(password,str) or not minimum <= len(password) <= 512:
        raise AuthError("Invalid password")

def ref(client, collection, key):
    return client.collection(collection).document(key)

def account_chain(client, tx, account_id, t):
    chain = {}
    child_role=None
    while account_id:
        if account_id in chain or len(chain)>=64:
            raise AuthError("Invalid hierarchy")
        row = ref(client,"accounts",account_id).get(transaction=tx).to_dict()
        if not row or row.get("role") not in ROLES or row.get("status")!="active":
            raise AuthError("Inactive account")
        if row.get("source")=="hosted_panel_sandbox_login":
            import os
            from panel_registry import customer_service
            if customer_service():
                raise AuthError("Inactive account")
            if child_role is not None:
                raise AuthError("Demo account cannot own descendants")
            if (os.getenv("IVEPLAY_HOSTED_BUYER_LOGIN_ENABLED")!="yes"
                    or os.getenv("IVEPLAY_PRIVATE_PANEL_PREVIEW")!="yes"
                    or os.getenv("ASAAS_ENVIRONMENT")!="sandbox"
                    or client.project!="iveplay"
                    or getattr(client,"_database_string",None)!="projects/iveplay/databases/(default)"
                    or os.getenv("FIRESTORE_EMULATOR_HOST")):
                raise AuthError("Inactive account")
        if child_role is not None and not valid_parent(row["role"],child_role):
            raise AuthError("Invalid parent role")
        child_role=row["role"]
        expiry=row.get("expires_at")
        if expiry is not None and expiry<=t:
            raise AuthError("Expired account")
        chain[account_id]=row
        parent=row.get("parent_id")
        if not parent:
            if row["role"]!="super_admin":
                raise AuthError("Invalid root")
            return chain
        if row["role"]=="super_admin":
            raise AuthError("Invalid hierarchy")
        account_id=parent
    raise AuthError("Invalid hierarchy")

def bootstrap(client, username, password, *, require_new=False, email=None):
    key=username_key(username)
    require_password(password,PANEL_PASSWORD_MIN if require_new else 16)
    if email is not None:
        if not require_new or not isinstance(email,str) or len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
            raise AuthError("Invalid founder email")
        email=email.lower()
    password_hash=generate_password_hash(password)
    ident=uuid.uuid4().hex
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        lock=ref(client,"system","super_admin")
        existing=lock.get(transaction=tx).to_dict()
        if existing:
            if require_new:
                raise AuthError("Founder already configured")
            return existing["account_id"]
        index=ref(client,"usernames",key)
        if index.get(transaction=tx).exists:
            raise AuthError("Username unavailable")
        account={"id":ident,"parent_id":None,"username":username,"password_hash":password_hash,"role":"super_admin","status":"active","expires_at":None,"created_at":t}
        if email is not None:
            email_index=ref(client,"account_emails",digest(email))
            if email_index.get(transaction=tx).exists:
                raise AuthError("Account identifier unavailable")
            account.update(email=email,email_verified=False)
            tx.create(email_index,{"account_id":ident})
        tx.create(ref(client,"accounts",ident),account)
        tx.create(index,{"account_id":ident})
        tx.create(lock,{"account_id":ident})
        return ident
    return apply(client.transaction())

def login(client, username, password, *, remember=False):
    key=username_key(username.strip() if isinstance(username,str) else username)
    require_password(password,1)
    token=secrets.token_urlsafe(32)
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        index=ref(client,"usernames",key).get(transaction=tx).to_dict()
        if not index:
            raise AuthError("Invalid credentials")
        ident=index["account_id"]
        account=account_chain(client,tx,ident,t)[ident]
        if not check_password_hash(account["password_hash"],password):
            raise AuthError("Invalid credentials")
        duration = REMEMBER_SECONDS if remember is True and account.get("source") != "hosted_panel_sandbox_login" else SESSION_SECONDS
        tx.create(ref(client,"sessions",digest(token)),{"account_id":ident,"expires_at":t+duration,"session_epoch":account.get("session_epoch",0)})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"session.login","target_id":ident,"created_at":t})
        return {"token":token,"role":account["role"],"expires_in":duration}
    return apply(client.transaction())

def session_actor(client,tx,token,t):
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        raise AuthError("Invalid session")
    session=ref(client,"sessions",digest(token)).get(transaction=tx).to_dict()
    if not session or session.get("expires_at",0)<=t:
        raise AuthError("Expired session")
    ident=session["account_id"]
    account=account_chain(client,tx,ident,t)[ident]
    if session.get("session_epoch",0)!=account.get("session_epoch",0):
        raise AuthError("Revoked session")
    if account.get("source")=="hosted_panel_sandbox_login":
        from flask import has_request_context, request
        if not has_request_context() or request.url_rule is None:
            raise AuthError("Demo account restricted")
        reads={"/api/me","/api/panels","/api/clients","/api/credits",
               "/api/credits/history","/api/finance","/api/finance/receipts",
               "/api/apps","/api/config","/api/session/history",
               "/api/notifications/preferences","/api/notifications/inbox"}
        method=request.method
        rule=request.url_rule.rule
        if not ((method in ("GET","HEAD") and rule in reads)
                or (method=="POST" and rule=="/api/session/resume")):
            raise AuthError("Demo account is read-only")
    return ident,account

def logout(client,token):
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        raise AuthError("Invalid session")
    ref(client,"sessions",digest(token)).delete()

def normalize_panel_contact(full_name=None,email=None,whatsapp=None):
    # Optional contact metadata; this is not proof of email ownership.
    contact={}
    for field,value,limit in (("full_name",full_name,120),("email",email,254),("whatsapp",whatsapp,32)):
        if value is None:
            continue
        if not isinstance(value,str) or len(value)>limit or any(ord(c)<32 for c in value):
            raise AuthError("Invalid contact details")
        value=value.strip()
        if not value:
            continue
        if field=="email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",value):
            raise AuthError("Invalid contact email")
        if field=="whatsapp":
            if not re.fullmatch(r"[+0-9 ()-]+",value):
                raise AuthError("Invalid contact phone")
            value=re.sub(r"\D","",value)
            if not 10<=len(value)<=15:
                raise AuthError("Invalid contact phone")
        contact[field]=value
    # Store contact email separately from verified identity email.
    if "email" in contact:
        contact["contact_email"]=contact.pop("email")
    return contact

def create_panel(client, token, username, password, role, days, mode="monthly", *, full_name=None, email=None, whatsapp=None, initial_credits=0, unit_price_cents=None, require_enrollment=False):
    if type(initial_credits) is not int or not 0<=initial_credits<=1000000 or (mode!="credits" and initial_credits):
        raise AuthError("Invalid initial credits")
    contact=normalize_panel_contact(full_name,email,whatsapp)
    key=username_key(username)
    require_password(password)
    if role not in ("chef_master","ultra_master","master_revenda") or mode not in ("monthly","credits") or (mode=="monthly" and (type(days) is not int or not 1<=days<=3650)) or (mode=="credits" and days is not None):
        raise AuthError("Invalid panel parameters")
    ident=uuid.uuid4().hex
    t=int(time.time())
    expiry=t+days*86400 if mode=="monthly" else None
    password_hash=generate_password_hash(password)
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        if not can_create_panel(actor["role"],role):
            raise AuthError("Forbidden")
        effective_expiry=min(expiry,actor["expires_at"]) if expiry is not None and actor.get("expires_at") is not None else expiry
        from firestore_permissions import has_intrinsic_unlimited_credits
        if mode=="monthly" and not has_intrinsic_unlimited_credits(actor["role"],actor):
            wallet=ref(client,"credit_wallets",actor_id).get(transaction=tx).to_dict() or {}
            if (wallet.get("unlimited_until") or 0)<effective_expiry:
                raise AuthError("Seller plan does not cover requested period")
        index=ref(client,"usernames",key)
        if index.get(transaction=tx).exists:
            raise AuthError("Username unavailable")
        if require_enrollment:
            import panel_enrollment as enrollment
            if not contact.get("contact_email"):
                raise AuthError("Invalid contact email")
            address=enrollment.normalize(contact["contact_email"])
            proof=enrollment.approval(client,tx,enrollment.direct(actor_id,role),username,address,int(time.time()))
            email_index=ref(client,"account_emails",digest(address))
            if email_index.get(transaction=tx).exists:
                raise AuthError("Invalid contact email")
        from resale_prices import MONTHLY, credit_terms
        if initial_credits:
            try:
                terms=credit_terms(actor["role"],initial_credits,unit_price_cents)
            except ValueError as exc:
                raise AuthError("Invalid credit price") from exc
            source=ref(client,"credit_wallets",actor_id)
            sw=source.get(transaction=tx).to_dict() or {}
            balance=sw.get("balance",0)
            if type(balance) is not int or balance<0:
                raise AuthError("Invalid balance")
            unlimited=has_intrinsic_unlimited_credits(actor["role"],actor) or (actor["role"] in ("ultra_master","chef_master") and (sw.get("unlimited_until") or 0)>t)
            if not unlimited and balance<initial_credits:
                raise AuthError("Insufficient credits")
            if not unlimited:
                tx.update(source,{"balance":balance-initial_credits})
            tx.create(ref(client,"credit_events",uuid.uuid4().hex),{"actor_id":actor_id,"source_id":actor_id,"destination_id":ident,"quantity":initial_credits,"source_debited":not unlimited,**terms,"action":"transfer","installation_id":None,"created_at":t})
        if require_enrollment:
            tx.delete(proof)
            tx.create(email_index,{"account_id":ident})
            contact.update(email=address,email_verified=True)
        tx.create(index,{"account_id":ident})
        tx.create(ref(client,"accounts",ident),{"id":ident,"parent_id":actor_id,"username":username,"password_hash":password_hash,"role":role,"mode":mode,"status":"active","expires_at":effective_expiry,"created_at":t,**({"monthly_price_cents":MONTHLY[role]} if mode=="monthly" else {}),**contact})
        tx.create(ref(client,"credit_wallets",ident),{"account_id":ident,"balance":initial_credits,"unlimited_until":effective_expiry if mode=="monthly" else None})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"panel.create","target_id":ident,"created_at":t})
        notice=client.collection("notification_inboxes").document(actor_id).collection("items").document("panel_"+ident)
        tx.create(notice,{"title":"Novo cliente de painel","body":"Um novo cliente de painel foi cadastrado.","category":"customers","created_at":t,"read":False,"push_pending":False})
        return {"id":ident,"expires_at":effective_expiry,"mode":mode},actor_id
    result,recipient=apply(client.transaction())
    try:
        from notification_fcm import send_notice
        send_notice(client,recipient,"customers")
    except Exception as exc:
        import logging
        logging.getLogger(__name__).warning("panel_customer_push_failed type=%s",type(exc).__name__)
    return result

def set_panel_status(client,token,target_id,status):
    if not isinstance(target_id,str) or not re.fullmatch(r"[0-9a-f]{32}",target_id) or status not in ("active","blocked"):
        raise AuthError("Invalid panel status")
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        chain={}
        key=target_id
        child_role=None
        while key:
            if key in chain or len(chain)>=64:
                raise AuthError("Invalid hierarchy")
            row=ref(client,"accounts",key).get(transaction=tx).to_dict()
            if not row or row.get("role") not in ROLES:
                raise AuthError("Unknown panel")
            if child_role is not None and not valid_parent(row["role"],child_role):
                raise AuthError("Invalid hierarchy")
            chain[key]=row
            child_role=row["role"]
            parent=row.get("parent_id")
            if not parent:
                if row["role"]!=FOUNDER:
                    raise AuthError("Invalid root")
                break
            if row["role"]==FOUNDER:
                raise AuthError("Invalid hierarchy")
            key=parent
        target=chain[target_id]
        if not can_manage_panel(actor_id,actor["role"],target_id,target["role"],chain):
            raise AuthError("Forbidden")
        # Pending accounts must complete verification; blocking must not bypass it.
        if target.get("status") not in ("active","blocked") or target.get("email_verified") is False:
            raise AuthError("Pending verification")
        # A subordinate may not undo a block imposed by its superior.
        blocked_by=target.get("blocked_by")
        if target.get("status")=="blocked" and blocked_by and blocked_by!=actor_id and actor["role"]!=FOUNDER:
            if blocked_by not in chain or actor_id not in list(chain)[list(chain).index(blocked_by)+1:]:
                raise AuthError("Block controlled by superior")
        if target["status"]==status:
            return {"ok":True,"status":status}
        tx.update(ref(client,"accounts",target_id),{"status":status,"blocked_by":actor_id if status=="blocked" else None,"session_epoch":target.get("session_epoch",0)+1})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"panel."+("block" if status=="blocked" else "unblock"),"target_id":target_id,"created_at":t})
        return {"ok":True,"status":status}
    return apply(client.transaction())


def reset_child_panel_password(client, token, target_id, current_password, new_password):
    """Reset a directly owned reseller account; reauthenticate and revoke old sessions."""
    if not isinstance(target_id,str) or not re.fullmatch(r"[0-9a-f]{32}",target_id):
        raise AuthError("Invalid panel")
    require_password(current_password,1)
    require_password(new_password)
    t=int(time.time())
    hashed=generate_password_hash(new_password)
    @firestore.transactional
    def apply(tx):
        ident,actor=session_actor(client,tx,token,t)
        if not check_password_hash(actor["password_hash"],current_password):
            raise AuthError("Invalid password")
        target_ref=ref(client,"accounts",target_id)
        target=target_ref.get(transaction=tx).to_dict()
        if not target or target.get("parent_id")!=ident or not can_create_panel(actor["role"],target.get("role")):
            raise AuthError("Forbidden")
        if target.get("status") not in ("active","blocked") or target.get("email_verified") is False:
            raise AuthError("Pending verification")
        tx.update(target_ref,{"password_hash":hashed,"session_epoch":target.get("session_epoch",0)+1})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"panel.password_reset","target_id":target_id,"created_at":t})
        return {"ok":True}
    return apply(client.transaction())

def update_child_panel_contact(client, token, target_id, full_name, email, whatsapp):
    """Only the direct seller may edit contact metadata, never login identity."""
    if not isinstance(target_id,str) or not re.fullmatch(r"[0-9a-f]{32}",target_id):
        raise AuthError("Invalid panel")
    contact=normalize_panel_contact(full_name,email,whatsapp)
    changes={k:contact.get(k,"") for k in ("full_name","contact_email","whatsapp")}
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        ident,actor=session_actor(client,tx,token,t)
        target_ref=ref(client,"accounts",target_id)
        target=target_ref.get(transaction=tx).to_dict()
        if not target or target.get("parent_id")!=ident or not can_create_panel(actor["role"],target.get("role")):
            raise AuthError("Forbidden")
        tx.update(target_ref,changes)
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"panel.contact.update","target_id":target_id,"created_at":t})
        return {"ok":True}
    return apply(client.transaction())
