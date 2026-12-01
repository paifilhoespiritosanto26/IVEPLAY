"""Invitation-based registration pilot. No production routes or mail delivery."""
import re
import secrets
import time
import uuid
from google.cloud import firestore
from werkzeug.security import generate_password_hash
from firestore_auth import AuthError, ref, digest, username_key, require_password, session_actor, account_chain

# Commercial CHEF creation stays disabled until all financial and administrative
# permission checks are migrated to distinguish founder from commercial CHEF.
ALLOWED={"super_admin":{"ultra_master","master_revenda"},"ultra_master":{"master_revenda"}}

def create_invite(client,token,role,mode,days=None):
    if role not in {"ultra_master","master_revenda"} or mode not in {"monthly","credits"}:
        raise AuthError("Invalid invitation")
    if mode=="monthly" and (type(days) is not int or not 1<=days<=31):
        raise AuthError("Invalid monthly validity")
    if mode=="credits" and days is not None:
        raise AuthError("Credit accounts have no monthly expiry")
    code=secrets.token_urlsafe(32)
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        ident,actor=session_actor(client,tx,token,t)
        if role not in ALLOWED.get(actor["role"],set()):
            raise AuthError("Forbidden")
        expiry=t+days*86400 if mode=="monthly" else None
        if expiry is not None and actor.get("expires_at") is not None and expiry>actor["expires_at"]:
            raise AuthError("Panel exceeds superior validity")
        tx.create(ref(client,"panel_invites",digest(code)),dict(parent_id=ident,role=role,mode=mode,days=days,expires_at=t+86400,used=False))
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),dict(actor_id=ident,action="panel.invite",created_at=t))
        return {"code":code,"expires_at":t+86400}
    return apply(client.transaction())

def register_invited(client,code,full_name,email,whatsapp,username,password,confirm_password):
    if not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",code):
        raise AuthError("Invalid invitation")
    if not isinstance(full_name,str) or not 2<=len(full_name.strip())<=120:
        raise AuthError("Invalid name")
    if not isinstance(email,str) or len(email)>254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email):
        raise AuthError("Invalid email")
    if not isinstance(whatsapp,str) or not re.fullmatch(r"\+?[0-9 ()-]{10,25}",whatsapp) or not 10<=len(re.sub(r"\D","",whatsapp))<=15:
        raise AuthError("Invalid WhatsApp")
    key=username_key(username)
    require_password(password)
    if password!=confirm_password:
        raise AuthError("Passwords do not match")
    hashed=generate_password_hash(password)
    ident=uuid.uuid4().hex
    t=int(time.time())
    email=email.lower()
    @firestore.transactional
    def apply(tx):
        invite_ref=ref(client,"panel_invites",digest(code))
        invite=invite_ref.get(transaction=tx).to_dict()
        if not invite or invite.get("used") or invite["expires_at"]<=t:
            raise AuthError("Invalid invitation")
        parent=invite["parent_id"]
        actor=account_chain(client,tx,parent,t)[parent]
        if invite["role"] not in ALLOWED.get(actor["role"],set()):
            raise AuthError("Forbidden")
        index=ref(client,"usernames",key)
        email_index=ref(client,"account_emails",digest(email))
        if index.get(transaction=tx).exists or email_index.get(transaction=tx).exists:
            raise AuthError("Account identifier unavailable")
        expiry=t+invite["days"]*86400 if invite["mode"]=="monthly" else None
        if expiry is not None and actor.get("expires_at") is not None and expiry>actor["expires_at"]:
            raise AuthError("Panel exceeds superior validity")
        tx.create(index,{"account_id":ident})
        tx.create(email_index,{"account_id":ident})
        tx.create(ref(client,"accounts",ident),dict(id=ident,parent_id=parent,role=invite["role"],mode=invite["mode"],username=username,password_hash=hashed,full_name=full_name.strip(),email=email,whatsapp=re.sub(r"\D","",whatsapp),email_verified=False,status="pending_email",expires_at=expiry,created_at=t))
        tx.update(invite_ref,{"used":True,"account_id":ident})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),dict(actor_id=parent,action="panel.register",target_id=ident,created_at=t))
        return {"id":ident,"status":"pending_email"}
    return apply(client.transaction())
