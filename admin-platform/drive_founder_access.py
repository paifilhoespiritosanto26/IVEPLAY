"""Server-side authorization for private Drive integration."""
import time
from google.cloud import firestore
import firestore_auth as auth
from firestore_permissions import FOUNDER

def require_drive_founder(client, tx, session, now):
    ident, actor = auth.session_actor(client, tx, session, now)
    if actor.get("role") != FOUNDER or actor.get("parent_id"):
        raise auth.AuthError("Forbidden")
    root = auth.ref(client, "system", "super_admin").get(transaction=tx).to_dict()
    if not root or root.get("account_id") != ident:
        raise auth.AuthError("Forbidden")
    return ident

def authorize_drive_session(client, session):
    @firestore.transactional
    def verify(tx):
        return require_drive_founder(client, tx, session, int(time.time()))
    return verify(client.transaction())
