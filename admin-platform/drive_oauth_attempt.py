"""Private short-lived OAuth state; no browser-visible verifier."""
import time
import re
from google.cloud import firestore
import firestore_auth as auth
from drive_founder_access import require_drive_founder
from drive_oauth_policy import authorization_request, REDIRECT_URI

def begin_attempt(client, session, client_id):
    attempt = authorization_request(client_id, REDIRECT_URI)
    now = int(time.time())
    doc = client.collection("private_drive_attempts").document(auth.digest(attempt["state"]))
    @firestore.transactional
    def create(tx):
        ident = require_drive_founder(client, tx, session, now)
        tx.create(doc, {"founder": ident, "session_digest": auth.digest(session),
                        "verifier": attempt["verifier"], "expires_at": now + 300})
    create(client.transaction())
    return attempt["url"]

def consume_attempt(client, session, state):
    if not isinstance(state, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", state):
        raise auth.AuthError("Invalid OAuth attempt")
    doc = client.collection("private_drive_attempts").document(auth.digest(state))
    @firestore.transactional
    def consume(tx):
        now = int(time.time())
        ident = require_drive_founder(client, tx, session, now)
        row = doc.get(transaction=tx).to_dict()
        if not row or row.get("expires_at", 0) <= now or row.get("founder") != ident or row.get("session_digest") != auth.digest(session):
            raise auth.AuthError("Invalid OAuth attempt")
        verifier = row["verifier"]
        tx.delete(doc)
        return verifier
    return consume(client.transaction())
