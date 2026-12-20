"""Read-only commercial projection for the pinned founder pair."""
from contextlib import closing
import re
from founder_sale_inbox import APPS, pinned


def merge(db, seller, private):
    if not pinned(db, seller):
        raise ValueError("Invalid founder")
    owner = db.collection("accounts").document(seller).get(timeout=3, retry=None).to_dict() or {}
    if (owner.get("role") != "super_admin" or owner.get("status") != "active"
            or owner.get("parent_id") is not None or owner.get("expires_at") is not None
            or owner.get("id") != seller or owner.get("source") != "commercial_bootstrap_v1"):
        raise ValueError("Invalid owner")
    rows = {(r["app"], r["mac"].upper()): r for r in private if not r.get("retired")}
    seen = set()
    query = db.collection("installations").where("owner_id", "==", seller).limit(5001)
    for i, snap in enumerate(query.stream(timeout=5, retry=None)):
        if i >= 5000:
            raise ValueError("Client scope exceeds pilot limit")
        d = snap.to_dict()
        app, mac = d.get("app"), str(d.get("mac")).upper()
        if (d.get("owner_id") != seller or d.get("archived_at") or d.get("retired")
                or app not in APPS or not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", mac)):
            continue
        key = app, mac
        old = rows.get(key, {})
        kind, expiry = d.get("license_kind"), d.get("expires_at")
        if kind not in ("trial", "paid") or type(expiry) is not int or expiry <= 0:
            kind, expiry = "unknown", None
        if key in seen or d.get("recovery_pending"):
            kind, expiry = "review", None
        seen.add(key)
        if kind == "unknown" and old.get("license_kind") == "paid" and old.get("expires_at"):
            continue
        rows[key] = dict(id="commercial:"+app+":"+mac, name=old.get("name", ""),
                         app=app, mac=mac, commercial=True, owner_id=None,
                         blocked=d.get("blocked") is not False, retired=False,
                         license_kind=kind, expires_at=expiry,
                         test_until=old.get("test_until") if kind == "unknown" else None)
    return list(rows.values()) + [r for r in private if r.get("retired")]


def combined(seller, rows):
    from mac_commercial_client import create_commercial_client
    with closing(create_commercial_client()) as db:
        return merge(db, seller, rows)
