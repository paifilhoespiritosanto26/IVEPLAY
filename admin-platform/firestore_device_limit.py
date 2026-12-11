"""Bounded mutation requests for isolated device service; no proxy trust."""
import hashlib
import ipaddress
import time
from google.cloud import firestore
from firestore_auth import ref

WINDOW = 300
LIMITS = {"register": 30, "trial": 30, "pair": 30, "quote": 30}

def reserve(client, operation, source, now=None):
    if operation not in LIMITS:
        raise ValueError("Unknown operation")
    now = int(time.time()) if now is None else now
    try:
        source = str(ipaddress.ip_address(source))
    except (ValueError, TypeError):
        source = "unknown"
    bucket = now // WINDOW
    digest = hashlib.sha256((operation + ":" + source).encode()).hexdigest()
    doc = ref(client, "device_request_limits", digest)
    @firestore.transactional
    def apply(tx):
        row = doc.get(transaction=tx).to_dict() or {}
        count = row.get("count", 0) if row.get("bucket") == bucket else 0
        if type(count) is not int or count < 0 or count >= LIMITS[operation]:
            return False, WINDOW - now % WINDOW
        tx.set(doc, {"bucket": bucket, "count": count + 1,
                     "expires_at": (bucket + 1) * WINDOW})
        return True, 0
    return apply(client.transaction())
