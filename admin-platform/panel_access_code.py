"""Direct reseller support. Never store the raw recovery code or put it in a URL."""
import re
import founder_email_recovery as recovery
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


def first_address(db, tx, child, address):
    # Contact alone is never authority. Require explicit seller approval on
    # issue, then recheck address and uniqueness before binding on redemption.
    from email.headerregistry import Address
    require(not child.get("email") and child.get("email_verified") is None
            and isinstance(address,str) and 0<len(address)<=254
            and address==str(child.get("contact_email","")).strip().lower()
            and re.fullmatch(r"[a-z0-9_+.-]+@[a-z0-9.-]+[.][a-z]{2,63}",address))
    try:
        require(Address(addr_spec=address).addr_spec==address)
    except ValueError:
        raise auth.AuthError("Invalid email")
    index=auth.ref(db,"account_emails",auth.digest(address))
    require(not index.get(transaction=tx).exists)
    return index


def issue(db, tx, session, target, password, now, address=None):
    actor, parent = auth.session_actor(db, tx, session, now)
    require(check_password_hash(parent["password_hash"], password))
    child = auth.account_chain(db, tx, target, now)[target]
    eligible(actor, parent, child)
    extra={}
    if address is not None:
        first_address(db,tx,child,address)
        extra["approved_email"]=auth.digest(address)
    code = recovery.new_code()
    tx.set(auth.ref(db, "panel_access_codes", target),
           dict(owner=actor, proof=recovery.code_proof(code), expires_at=now+TTL,
                epoch=child.get("session_epoch", 0), owner_epoch=parent.get("session_epoch", 0),**extra))
    audit(db, tx, actor, "panel.code_issued", target, now)
    return dict(code=code, username=child["username"])


class WrongCode(auth.AuthError):
    pass


def consume(db, tx, username, code, password, now):
    index = auth.ref(db, "usernames", auth.username_key(username)).get(transaction=tx).to_dict()
    require(index)
    target = index["account_id"]
    doc = auth.ref(db, "panel_access_codes", target)
    row = doc.get(transaction=tx).to_dict()
    require(row and row["expires_at"] > now and row.get("errors",0)<5)
    if not recovery.matches(row,code,auth.digest,"[A-Za-z0-9_-]{24}"):
        recovery.record_error(tx,doc,row)
        raise WrongCode("Access denied")
    chain = auth.account_chain(db, tx, target, now)
    owner = row["owner"]
    require(owner in chain)
    child, parent = chain[target], chain[owner]
    eligible(owner, parent, child)
    require(row["epoch"] == child.get("session_epoch", 0)
            and row["owner_epoch"] == parent.get("session_epoch", 0))
    changes=dict(password_hash=generate_password_hash(password), session_epoch=row["epoch"]+1)
    if "approved_email" in row:
        address=str(child.get("contact_email","")).strip().lower()
        require(auth.digest(address)==row["approved_email"])
        index=first_address(db,tx,child,address)
        tx.create(index,{"account_id":target})
        changes.update(email=address,email_verified=True)
        audit(db,tx,target,"panel.email_confirmed",target,now)
    tx.update(auth.ref(db,"accounts",target),changes)
    tx.delete(doc)
    audit(db, tx, target, "panel.code_redeemed", target, now)
    return dict(ok=True)


def register(app, db):
    @app.post("/api/panels/<ident>/access-code")
    def panel_access_issue(ident):
        data = request.get_json(silent=True)
        header = request.headers.get("Authorization","")
        require(re.fullmatch(r"[a-f0-9]{32}", ident) and re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", header)
                and isinstance(data, dict) and set(data) in ({"current_password"},{"current_password","confirm_email"}))
        address=None
        if "confirm_email" in data:
            import founder_email_recovery as mail
            require(isinstance(data["confirm_email"],str))
            address=data["confirm_email"].strip().lower()
            if not mail.ready():
                return jsonify(error="mail_unavailable"),503
        auth.require_password(data["current_password"], 1)
        if not reserve_login_attempt(db, "issue:"+ident, request.remote_addr)[0]:
            return jsonify(error="limit"), 429
        @firestore.transactional
        def apply(tx):
            return issue(db, tx, header[7:], ident, data["current_password"], int(time.time()),address)
        result=apply(db.transaction())
        if address is None:
            return jsonify(result)
        try:
            mail.deliver(address,result["code"],"first_access")
        except Exception as exc:
            mail.report_error("first_access",exc)
            return jsonify(error="mail_unavailable"),503
        mail.mail_log.info("panel_mail purpose=first_access result=accepted")
        return jsonify(ok=True)

    @app.post("/api/session/recover-panel")
    def panel_access_consume():
        data = request.get_json(silent=True)
        require(isinstance(data, dict) and set(data) == {"username","code","password","confirm_password"})
        code, password = data["code"], data["password"]
        require(isinstance(code,str) and re.fullmatch("[0-9]{6}|[A-Za-z0-9_-]{24}", code)
                and password == data["confirm_password"] and password != code)
        auth.require_password(password, 16)
        key = auth.username_key(data["username"])
        if not reserve_login_attempt(db, "recover:"+key, request.remote_addr)[0]:
            return jsonify(error="limit"), 429
        @firestore.transactional
        def apply(tx):
            try:
                return consume(db, tx, data["username"], code, password, int(time.time()))
            except WrongCode:
                # Commit the failed attempt before returning the generic denial.
                return None
        result=apply(db.transaction())
        require(result)
        return jsonify(result)
