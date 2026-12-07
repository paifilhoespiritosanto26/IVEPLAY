"""Private FCM delivery helper; no public endpoint or automatic financial actions."""
import hashlib
import os
import re
import time
from google.cloud import firestore
import firestore_auth as auth

CATEGORIES = frozenset(("pix", "sales", "customers", "renewals", "withdrawals", "activations"))

def send_notice(client, account_id, category):
    """Send only a generic alert; authenticated inbox remains the source of details."""
    if os.environ.get("IVEPLAY_NOTIFICATION_FCM_SEND") != "yes":
        return {"sent": 0, "enabled": False}
    if not isinstance(account_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", account_id) or category not in CATEGORIES:
        raise ValueError("Invalid notification recipient or category")
    import firebase_admin
    from firebase_admin import credentials, messaging
    try:
        app = firebase_admin.get_app("iveplay-notifications")
    except ValueError:
        cred = credentials.Certificate("/etc/secrets/firebase-service-account.json")
        if cred.project_id != "iveplay":
            raise RuntimeError("Unexpected FCM project")
        try:
            app = firebase_admin.initialize_app(cred, {"projectId": "iveplay"}, name="iveplay-notifications")
        except ValueError:
            app = firebase_admin.get_app("iveplay-notifications")
    if app.project_id != "iveplay":
        raise RuntimeError("Unexpected FCM project")
    collection = client.collection("private_notification_devices")
    sent = failed = 0
    for candidate in collection.where(filter=firestore.FieldFilter("account_id", "==", account_id)).limit(50).stream():
        @firestore.transactional
        def verify(tx):
            now = int(time.time())
            row = candidate.reference.get(transaction=tx).to_dict() or {}
            if row.get("account_id") != account_id or row.get("expires_at", 0) <= now:
                return None
            key, token = row.get("session_key"), row.get("token")
            if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
                return None
            if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_:.-]{20,4096}", token):
                return None
            if hashlib.sha256(token.encode("ascii")).hexdigest() != candidate.id:
                return None
            session = auth.ref(client, "sessions", key).get(transaction=tx).to_dict() or {}
            if session.get("account_id") != account_id or session.get("expires_at", 0) <= now:
                return None
            try:
                actor = auth.account_chain(client, tx, account_id, now)[account_id]
            except auth.AuthError:
                return None
            if session.get("session_epoch", 0) != actor.get("session_epoch", 0) or row.get("session_epoch") != actor.get("session_epoch", 0):
                return None
            prefs = client.collection("notification_preferences").document(account_id).get(transaction=tx).to_dict() or {}
            if prefs.get("enabled") is not True or (prefs.get("categories") or {}).get(category) is not True:
                return None
            return token
        token = verify(client.transaction())
        if token is None:
            continue
        try:
            messaging.send(messaging.Message(token=token, data={"title": "IVEPLAY", "body": "Voce tem uma nova notificacao. Abra o painel para consultar."}), app=app)
            sent += 1
        except (messaging.UnregisteredError, firebase_admin.exceptions.FirebaseError, ValueError):
            failed += 1
    return {"enabled": True, "sent": sent, "failed": failed}
