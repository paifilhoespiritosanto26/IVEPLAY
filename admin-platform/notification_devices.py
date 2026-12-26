"""Opt-in, session-bound notification device registry for panel homologation."""
import hashlib
import re
import time
from flask import jsonify, request
from google.cloud import firestore
import firestore_auth as auth

TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_:.-]{20,4096}")
LEASE_SECONDS = auth.REMEMBER_SECONDS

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
        if not isinstance(payload, dict) or set(payload) != {"token"}:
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
            # A browser cannot remain enrolled past its own authenticated session.
            if existing and existing.get("account_id") != ident and existing.get("expires_at", 0) > now:
                previous = existing.get("session_key", "")
                if not isinstance(previous, str) or not re.fullmatch("[a-f0-9]{64}", previous):
                    return False
                prior = auth.ref(client, "sessions", previous).get(transaction=tx).to_dict() or {}
                if prior.get("expires_at", 0) > now:
                    return False
            session = auth.ref(client,"sessions",session_key).get(transaction=tx).to_dict() or {}
            expiry = min(now + LEASE_SECONDS,session.get("expires_at",0))
            if session.get("account_id") != ident or expiry <= now:
                return False
            tx.set(doc, {"account_id": ident, "session_key": session_key,
                         "session_epoch": actor.get("session_epoch", 0),
                         "token": token, "updated_at": now,
                         "expires_at": expiry})
            return True

        if not apply(client.transaction()):
            return jsonify(error="Device unavailable or notifications disabled"), 409
        response = jsonify(ok=True)
        response.headers["Cache-Control"] = "no-store"
        return response

