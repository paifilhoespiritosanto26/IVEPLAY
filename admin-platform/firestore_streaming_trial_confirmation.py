"""Internal transaction for recording a verified supplier outcome.

No public route, no external requests, and no credentials stored here.
The caller must be a trusted server-side worker.
"""
import time
from google.cloud import firestore
import firestore_auth as auth
from firestore_streaming_trial_outcome import outcome_patch

def record_outcome(client, ident, owner_id, request_id, outcome, expires_at=None):
    now = int(time.time())
    @firestore.transactional
    def apply(tx):
        device = auth.ref(client, "installations", ident).get(transaction=tx).to_dict()
        if not device or device.get("owner_id") != owner_id or not owner_id:
            raise PermissionError("Device ownership mismatch")
        auth.account_chain(client, tx, owner_id, now)
        doc = auth.ref(client, "iptv_trials", ident)
        row = doc.get(transaction=tx).to_dict()
        if not row or row.get("owner_id") != owner_id or row.get("app") != device.get("app"):
            raise PermissionError("Trial ownership mismatch")
        patch = outcome_patch(row, request_id, outcome, now, expires_at)
        if patch:
            tx.update(doc, patch)
        return {"status": outcome, "changed": bool(patch)}
    return apply(client.transaction())
