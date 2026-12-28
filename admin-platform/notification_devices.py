"""Opt-in browser registration. A push-only grant never changes the panel login deadline."""
import hashlib
import re
import time
from flask import jsonify, request
from google.cloud import firestore
import firestore_auth as auth

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_:.-]{20,4096}")
LEASE_SECONDS = auth.REMEMBER_SECONDS
PUSH_SECONDS = 90 * 86400


def valid_push_grant(client, tx, ident, actor, key, row, session, pref, now):
    """An explicit personal-device grant applies only to push and one pinned founder."""
    until = row.get("expires_at")
    if (row.get("push_only") is not True or type(until) is not int
            or not now < until <= now + PUSH_SECONDS
            or actor.get("role") != "super_admin" or actor.get("parent_id")
            or session.get("account_id") != ident or row.get("account_id") != ident
            or session.get("phone_key") != key or session.get("phone_until") != until
            or session.get("session_epoch", 0) != actor.get("session_epoch", 0)
            or row.get("session_epoch") != actor.get("session_epoch", 0)
            or row.get("push_epoch") != pref.get("push_epoch", 0)
            or pref.get("enabled") is not True):
        return False
    root = auth.ref(client, "system", "super_admin").get(transaction=tx).to_dict() or {}
    return root.get("account_id") == ident



def register_device_routes(app, client):
    @app.route("/api/notifications/device", methods=["PUT", "DELETE"])
    def notification_device():
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        session_token = header[7:]
        if request.content_length is None or request.content_length > 8192:
            return jsonify(error="Invalid device request"), 400
        payload = request.get_json(silent=True)
        extended = (request.method == "PUT" and isinstance(payload, dict)
                    and set(payload) == {"token", "push_days"}
                    and type(payload["push_days"]) is int and payload["push_days"] == 90)
        if not isinstance(payload, dict) or (set(payload) != {"token"} and not extended):
            return jsonify(error="Invalid device request"), 400
        token = payload["token"]
        if not isinstance(token, str) or not TOKEN_PATTERN.fullmatch(token):
            return jsonify(error="Invalid device token"), 400
        now = int(time.time())
        key = hashlib.sha256(token.encode("ascii")).hexdigest()
        session_key = hashlib.sha256(session_token.encode("utf-8")).hexdigest()

        @firestore.transactional
        def apply(tx):
            ident, actor = auth.session_actor(client, tx, session_token, now)
            doc = client.collection("private_notification_devices").document(key)
            existing = doc.get(transaction=tx).to_dict() or {}
            if request.method == "DELETE":
                if existing.get("account_id") == ident and existing.get("session_key") == session_key:
                    tx.delete(doc)
                return True
            pref = client.collection("notification_preferences").document(ident).get(transaction=tx).to_dict() or {}
            if pref.get("enabled") is not True:
                return False
            # A different user cannot take over a live registration.
            if existing and existing.get("account_id") != ident and existing.get("expires_at", 0) > now:
                previous = existing.get("session_key", "")
                if not isinstance(previous, str) or not re.fullmatch("[a-f0-9]{64}", previous):
                    return False
                prior = auth.ref(client, "sessions", previous).get(transaction=tx).to_dict() or {}
                if max(prior.get("expires_at", 0), prior.get("phone_until", 0)) > now:
                    return False
            session = auth.ref(client,"sessions",session_key).get(transaction=tx).to_dict() or {}
            expiry = min(now + LEASE_SECONDS,session.get("expires_at",0))
            if session.get("account_id") != ident or expiry <= now:
                return False
            scoped = False
            if extended:
                from drive_founder_access import require_drive_founder
                require_drive_founder(client, tx, session_token, now)
                scoped = True
            elif existing.get("account_id") == ident and existing.get("push_only") is True:
                previous = existing.get("session_key", "")
                if re.fullmatch("[a-f0-9]{64}", previous):
                    old = session if previous == session_key else (
                        auth.ref(client, "sessions", previous).get(transaction=tx).to_dict() or {})
                    scoped = valid_push_grant(client,tx,ident,actor,key,existing,old,pref,now)
            row = {"account_id": ident, "session_key": session_key,
                   "session_epoch": actor.get("session_epoch", 0),
                   "token": token, "updated_at": now}
            if scoped:
                expiry = now + PUSH_SECONDS
                row.update(push_only=True, push_epoch=pref.get("push_epoch", 0))
                # Expiry for admin access remains unchanged. Logout deletes this
                # session, immediately cancelling both standard and scoped push.
                tx.update(auth.ref(client, "sessions", session_key),
                          {"phone_key":key, "phone_until":expiry})
            tx.set(doc, {**row, "expires_at":expiry})
            return {"expires_at":expiry, "push_only":scoped}

        result = apply(client.transaction())
        if not result:
            return jsonify(error="Device unavailable or notifications disabled"), 409
        response = jsonify(ok=True, **result) if request.method=="PUT" else jsonify(ok=True)
        response.headers["Cache-Control"] = "no-store"
        return response

