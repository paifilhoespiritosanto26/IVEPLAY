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

from firestore_permissions import ROLES, can_create_panel, valid_parent, FOUNDER
SESSION_SECONDS = 8 * 3600

def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def username_key(username):
    if not isinstance(username,str) or not re.fullmatch(r"[A-Za-z0-9_.@-]{1,80}",username):
        raise AuthError("Invalid username")
    return digest(username.lower())

def require_password(password, minimum=12):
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

def bootstrap(client, username, password):
    key=username_key(username)
    require_password(password,16)
    password_hash=generate_password_hash(password)
    ident=uuid.uuid4().hex
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        lock=ref(client,"system","super_admin")
        existing=lock.get(transaction=tx).to_dict()
        if existing:
            return existing["account_id"]
        index=ref(client,"usernames",key)
        if index.get(transaction=tx).exists:
            raise AuthError("Username unavailable")
        tx.create(ref(client,"accounts",ident),{"id":ident,"parent_id":None,"username":username,"password_hash":password_hash,"role":"super_admin","status":"active","expires_at":None,"created_at":t})
        tx.create(index,{"account_id":ident})
        tx.create(lock,{"account_id":ident})
        return ident
    return apply(client.transaction())

def login(client, username, password):
    key=username_key(username)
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
        tx.create(ref(client,"sessions",digest(token)),{"account_id":ident,"expires_at":t+SESSION_SECONDS})
        return {"token":token,"role":account["role"],"expires_in":SESSION_SECONDS}
    return apply(client.transaction())

def session_actor(client,tx,token,t):
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        raise AuthError("Invalid session")
    session=ref(client,"sessions",digest(token)).get(transaction=tx).to_dict()
    if not session or session.get("expires_at",0)<=t:
        raise AuthError("Expired session")
    ident=session["account_id"]
    return ident,account_chain(client,tx,ident,t)[ident]

def logout(client,token):
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
        raise AuthError("Invalid session")
    ref(client,"sessions",digest(token)).delete()

def create_panel(client, token, username, password, role, days):
    key=username_key(username)
    require_password(password)
    if role not in ("ultra_master","master_revenda") or type(days) is not int or not 1<=days<=3650:
        raise AuthError("Invalid panel parameters")
    ident=uuid.uuid4().hex
    t=int(time.time())
    expiry=t+days*86400
    password_hash=generate_password_hash(password)
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        if not can_create_panel(actor["role"],role):
            raise AuthError("Forbidden")
        if actor.get("expires_at") is not None and expiry>actor["expires_at"]:
            raise AuthError("Panel exceeds superior validity")
        index=ref(client,"usernames",key)
        if index.get(transaction=tx).exists:
            raise AuthError("Username unavailable")
        tx.create(index,{"account_id":ident})
        tx.create(ref(client,"accounts",ident),{"id":ident,"parent_id":actor_id,"username":username,"password_hash":password_hash,"role":role,"status":"active","expires_at":expiry,"created_at":t})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"panel.create","target_id":ident,"created_at":t})
        return {"id":ident,"expires_at":expiry}
    return apply(client.transaction())
