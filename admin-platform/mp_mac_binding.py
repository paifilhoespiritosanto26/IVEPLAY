"""Bind a test receipt to the authorized installation, never to a browser session."""
import hashlib
import json
import re

from mac_license_transition_preflight import BASE_PLANS, MacTransitionError
from mp_mac_preview import APPS, PLANS


def snapshot(repo, ident, key, months, now, seller):
    if type(months) is not int or months not in BASE_PLANS:
        raise MacTransitionError("Invalid plan")
    days, cents = BASE_PLANS[months]
    if cents != PLANS[months]:
        raise MacTransitionError("Catalog mismatch")

    def read(tx):
        row = repo._device(tx, ident, key)
        repo._seller(tx, row, now)
        expiry = row.get("expires_at")
        kind = row.get("license_kind")
        if (row.get("blocked") is not False or row.get("app") not in APPS
                or any(row.get(k) for k in ("retired", "archived_at", "recovery_pending"))
                or kind not in (None, "unknown", "trial", "paid")
                or (kind is None and (expiry is not None or row.get("trial_started_at") is not None))
                or (expiry is not None and (type(expiry) is not int or expiry < 0))
                or not re.fullmatch(r"[a-f0-9]{64}", row.get("key_hash") or "")
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", row.get("owner_id") or "")
                or not re.fullmatch(r"(?:[a-fA-F0-9]{2}:){5}[a-fA-F0-9]{2}", row.get("mac") or "")):
            raise MacTransitionError("Invalid test installation")
        fields = ["mp-test-v2", seller, ident, row["owner_id"], row["key_hash"],
                  row["mac"], row["app"], kind, expiry, months, days, cents]
        ref = "iveplay-" + hashlib.sha256(json.dumps(fields).encode()).hexdigest()[:32]
        return ref, row["app"], expiry or 0, days, "renewal" if kind == "paid" else "activation"

    return repo._run(read)
