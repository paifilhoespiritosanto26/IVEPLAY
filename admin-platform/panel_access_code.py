"""Direct reseller support. Never store the raw recovery code or put it in a URL."""
import re
import secrets
import time
import uuid
from flask import jsonify, request
from google.cloud import firestore
from werkzeug.security import check_password_hash, generate_password_hash
import firestore_auth as auth
from firestore_permissions import can_create_panel
from firestore_login_limit import reserve_login_attempt

TTL = 900


def require(ok):
    if not ok:
        raise auth.AuthError("Access denied")


def eligible(parent_id, parent, child):
    require(child.get("parent_id") == parent_id and child.get("email_verified") is not False
            and not child.get("source") and child.get("status") == "active"
            and can_create_panel(parent["role"], child["role"]))


def audit(db, tx, actor, action, target, now):
    tx.create(auth.ref(db, "audit_events", uuid.uuid4().hex),
              dict(actor_id=actor, action=action, target_id=target, created_at=now))


def issue(db, tx, session, target, password, now):
    actor, parent = auth.session_actor(db, tx, session, now)
    require(check_password_hash(parent["password_hash"], password))
    child = auth.account_chain(db, tx, target, now)[target]
    eligible(actor, parent, child)
    code = secrets.token_urlsafe(18)
    tx.set(auth.ref(db, "panel_access_codes", target),
           dict(owner=actor, proof=auth.digest(code), expires_at=now+TTL,
                epoch=child.get("session_epoch", 0), owner_epoch=parent.get("session_epoch", 0)))
    audit(db, tx, actor, "panel.code_issued", target, now)
    return dict(code=code, username=child["username"])


def consume(db, tx, username, code, password, now):
    index = auth.ref(db, "usernames", auth.username_key(username)).get(transaction=tx).to_dict()
    require(index)
    target = index["account_id"]
    doc = auth.ref(db, "panel_access_codes", target)
    row = doc.get(transaction=tx).to_dict()
    require(row and row["expires_at"] > now and secrets.compare_digest(row["proof"], auth.digest(code)))
    chain = auth.account_chain(db, tx, target, now)
    owner = row["owner"]
    require(owner in chain)
    child, parent = chain[target], chain[owner]
    eligible(owner, parent, child)
    require(row["epoch"] == child.get("session_epoch", 0)
            and row["owner_epoch"] == parent.get("session_epoch", 0))
    tx.update(auth.ref(db, "accounts", target),
              dict(password_hash=generate_password_hash(password), session_epoch=row["epoch"]+1))
    tx.delete(doc)
    audit(db, tx, target, "panel.code_redeemed", target, now)
    return dict(ok=True)


def register(app, db):
    @app.post("/api/panels/<ident>/access-code")
    def panel_access_issue(ident):
        data = request.get_json(silent=True)
        header = request.headers.get("Authorization","")
        require(re.fullmatch(r"[a-f0-9]{32}", ident) and re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", header)
                and isinstance(data, dict) and set(data) == {"current_password"})
        auth.require_password(data["current_password"], 1)
        if not reserve_login_attempt(db, "issue:"+ident, request.remote_addr)[0]:
            return jsonify(error="limit"), 429
        @firestore.transactional
        def apply(tx):
            return issue(db, tx, header[7:], ident, data["current_password"], int(time.time()))
        return jsonify(apply(db.transaction()))

    @app.post("/api/session/recover-panel")
    def panel_access_consume():
        data = request.get_json(silent=True)
        require(isinstance(data, dict) and set(data) == {"username","code","password","confirm_password"})
        code, password = data["code"], data["password"]
        require(isinstance(code,str) and re.fullmatch("[A-Za-z0-9_-]{24}", code)
                and password == data["confirm_password"] and password != code)
        auth.require_password(password, 16)
        key = auth.username_key(data["username"])
        if not reserve_login_attempt(db, "recover:"+key, request.remote_addr)[0]:
            return jsonify(error="limit"), 429
        @firestore.transactional
        def apply(tx):
            return consume(db, tx, data["username"], code, password, int(time.time()))
        return jsonify(apply(db.transaction()))
