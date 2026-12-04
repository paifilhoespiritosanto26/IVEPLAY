"""One-time read-only license handoff prototype. Emulator only; no HTTP routes."""
import os
import re
import secrets
import time
from google.cloud import firestore
from firestore_devices import authenticated_device, digest, state, DeviceError

def require_emulator(client):
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
        raise RuntimeError("Disposable emulator required")

def issue(client, ident, device_key):
    require_emulator(client)
    code = secrets.token_urlsafe(32)
    t = int(time.time())
    ticket = client.collection("portal_handoffs").document(digest(code))
    @firestore.transactional
    def apply(tx):
        _, row = authenticated_device(client, tx, ident, device_key)
        if row.get("retired"):
            raise DeviceError("Handoff unavailable")
        tx.create(ticket, {"installation_id": ident, "key_hash": row["key_hash"], "expires_at": t + 120})
        return {"code": code, "expires_at": t + 120}
    return apply(client.transaction())

def redeem(client, code):
    require_emulator(client)
    if not isinstance(code, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", code):
        raise DeviceError("Handoff unavailable")
    t = int(time.time())
    ticket = client.collection("portal_handoffs").document(digest(code))
    @firestore.transactional
    def apply(tx):
        proof = ticket.get(transaction=tx).to_dict()
        if not proof or proof["expires_at"] <= t:
            raise DeviceError("Handoff unavailable")
        row = client.collection("installations").document(proof["installation_id"]).get(transaction=tx).to_dict()
        if not row or row.get("retired") or row.get("key_hash") != proof["key_hash"]:
            raise DeviceError("Handoff unavailable")
        current = state(row, t)
        tx.delete(ticket)
        return {k: current[k] for k in ("app", "mac", "active", "blocked", "expires_at", "trial_available", "license_kind", "server_time")}
    return apply(client.transaction())
