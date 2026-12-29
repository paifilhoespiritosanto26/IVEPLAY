"""One-use request links. Supplier credentials never enter this service."""
import hashlib
import re
import secrets
import time
import founder_details

from flask import jsonify, request
from google.cloud import firestore
import firestore_auth as auth
from notification_fcm import send_notice


def valid(condition):
    if not condition:
        raise ValueError("Invalid request")


def payload():
    valid(request.content_length and request.content_length <= 2048)
    data = request.get_json(silent=True)
    valid(isinstance(data, dict))
    return data


def ticket(db, code):
    valid(isinstance(code, str) and re.fullmatch("[A-Za-z0-9_-]{43}", code))
    return db.collection("stream_invites").document(hashlib.sha256(code.encode()).hexdigest())


def orders(db, owner):
    return db.collection("stream_desks").document(owner).collection("orders")


def submit(db, tx, data, now, key):
    valid(set(data) == {"code", "app", "mac", "kind", "name"})
    valid(all(isinstance(v, str) for v in data.values()))
    valid(data["kind"] in ("trial", "monthly", "calendar", "renew"))
    valid(data["app"] in ("Original", "Pro", "Premium", "Ultra HD"))
    name = data["name"].strip()
    valid(re.fullmatch(r"[\w .'-]{2,48}", name))
    mac = data["mac"].strip().replace("-", ":").upper()
    valid(re.fullmatch("[A-F0-9]{2}(:[A-F0-9]{2}){5}", mac))
    ref = ticket(db, data["code"])
    invite = ref.get(transaction=tx).to_dict() or {}
    valid(invite.get("until", 0) > now)
    owner = invite["owner"]
    auth.account_chain(db, tx, owner, now)
    tx.delete(ref)
    tx.create(orders(db, owner).document(key), dict(
        name=name, mac=mac, app=data["app"], kind=data["kind"], state="pending",
        created_at=now, cents=0 if data["kind"] == "trial" else 2500))
    inbox = db.collection("notification_inboxes").document(owner).collection("items")
    tx.create(inbox.document("stream_" + key), dict(
        title="Pedido de streaming", body="Abra a central para atender o pedido.",
        category="sales", created_at=now, read=False, push_pending=False))
    return owner


def manage(db, tx, owner, data, now):
    action = data.get("action")
    col = orders(db, owner)
    if action == "invite":
        code = secrets.token_urlsafe(32)
        tx.create(ticket(db, code), dict(owner=owner, until=now + 86400))
        return dict(code=code)
    if action == "list":
        state = data.get("state")
        valid(state in ("pending", "done", "cancelled"))
        query = col.where(filter=firestore.FieldFilter("state", "==", state))
        # Page by document ID without requiring a composite index.
        if "after" in data:
            valid(isinstance(data["after"], str) and re.fullmatch("[0-9a-f]{32}", data["after"]))
            cursor = col.document(data["after"]).get(transaction=tx)
            valid(cursor.exists)
            query = query.order_by("__name__", direction=firestore.Query.DESCENDING).start_after(cursor)
        else:
            query = query.order_by("__name__", direction=firestore.Query.DESCENDING)
        rows = [dict(id=x.id, **x.to_dict()) for x in query.limit(51).stream(transaction=tx)]
        return dict(items=rows[:50], more=len(rows)>50)
    valid(action in ("done", "cancelled"))
    key = data.get("id")
    valid(isinstance(key, str) and re.fullmatch("[0-9a-f]{32}", key))
    ref = col.document(key)
    row = ref.get(transaction=tx).to_dict() or {}
    valid(row.get("state") == "pending")
    if row.get("automatic"):
        valid(row.get("stage") == "review" and data.get("reconciled") is True)
        valid(not row.get("paid") or action == "done")
        valid(action != "done" or row.get("paid") or row["kind"]=="trial")
        target = "|".join([row["app"], row["mac"], "trial" if row["kind"]=="trial" else "subscription"])
        guard = db.collection("stream_desks").document(owner).collection("sigma_claims").document(
            hashlib.sha256(target.encode()).hexdigest())
        reserved = guard.get(transaction=tx).to_dict() or {}
        if reserved.get("order")==key and reserved.get("reserved"):
            if action == "cancelled":
                tx.delete(guard)
            else:
                tx.set(guard,dict(order=key,expires_at=data.get("expiry")))
    if row.get("sigma_state")=="issuing":
        valid(now >= row["sigma_started"]+600 and data.get("reconciled") is True)
    if row.get("sigma_state")=="review":
        valid(data.get("reconciled") is True)
    if row.get("sigma_state")=="issued":
        valid(action=="done" or now >= row["sigma_expiry"])
        data["expiry"]=row["sigma_expiry"]
    changes = dict(state=action, closed_at=now)
    if action == "done":
        expiry = data.get("expiry")
        valid(type(expiry) is int and now < expiry <= now + 366*86400)
        valid(data.get("delivered") is True)
        valid(row["kind"] == "trial" or data.get("paid") is True)
        changes.update(expires_at=expiry, paid=row["kind"] != "trial")
    tx.update(ref, changes)
    return dict(ok=True)


def register(app, client):
    @app.get("/streaming")
    def streaming_page():
        return app.send_static_file("streaming.html")

    @app.post("/api/streaming/desk")
    def streaming_desk():
        data = payload()
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise auth.AuthError("Missing session")

        @firestore.transactional
        def apply(tx):
            now = int(time.time())
            owner, _ = auth.session_actor(client, tx, header[7:], now)
            return manage(client, tx, owner, data, now)
        return jsonify(apply(client.transaction()))

    @app.post("/api/streaming/request")
    def streaming_request():
        data = payload()
        key = f"{time.time_ns():016x}" + secrets.token_hex(8)

        @firestore.transactional
        def create(tx):
            return submit(client, tx, data, int(time.time()), key)
        owner = create(client.transaction())
        try:
            send_notice(client, owner, "sales", notice_kind="stream_request",
                            details=founder_details.snapshot(data, int(time.time())))
        except Exception as exc:
            app.logger.warning("stream_push_failed type=%s", type(exc).__name__)
        return jsonify(ok=True), 201
