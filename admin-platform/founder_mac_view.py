"""Read-only commercial projection for the pinned founder pair."""
from contextlib import closing
import re
from founder_sale_inbox import APPS


def merge(db, seller, private, *, sources=None):
    from catalog_checkout import SOURCE as CATALOG_TICKET
    from commercial_resellers import owner_valid
    if not owner_valid(db,seller):
        raise ValueError("Unverified seller")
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
        if kind in (None, "unknown") and expiry is None and d.get("trial_started_at") is None:
            kind, expiry = "unknown", None
        elif kind not in ("trial", "paid") or type(expiry) is not int or expiry <= 0:
            kind, expiry = "review", None
        if key in seen or d.get("recovery_pending"):
            kind, expiry = "review", None
        if sources is not None:
            sources[key] = None if key in seen else (snap.id,d)
        seen.add(key)
        if kind == "unknown" and old.get("license_kind") == "paid" and old.get("expires_at"):
            continue
        rows[key] = dict(id="commercial:"+app+":"+mac, name=old.get("name", ""),
                         app=app, mac=mac, commercial=True, owner_id=None,
                         blocked=d.get("blocked") is not False, retired=False,
                         license_kind=kind, expires_at=expiry,
                         test_until=old.get("test_until") if kind == "unknown" else None)
        # Only this source is created atomically with an activation portal ticket.
        # This establishes a request, never a successful visit, payment or refusal.
        created = d.get("created_at")
        if (kind == "unknown" and d.get("source") == CATALOG_TICKET
                and type(created) is int and 0 < created < 253402300800):
            rows[key]["portal_requested_at"] = created
            if (old.get("id") == d.get("id") == snap.id and old.get("license_kind") == "trial"
                    and type(old.get("expires_at")) is int and old["expires_at"] > 0):
                rows[key].update(license_kind="trial", expires_at=old["expires_at"],
                                 blocked=rows[key]["blocked"] or bool(old.get("blocked")))
    return list(rows.values()) + [r for r in private if r.get("retired")]


def combined(seller, rows):
    from mac_commercial_client import create_commercial_client
    with closing(create_commercial_client()) as db:
        return merge(db, seller, rows)


def _payment_check(db, seller, ident, device):
    """Read local order evidence only. Never initiate a checkout or call a bank."""
    pending = db.collection("mp_mac_pending").document(ident).get(timeout=3, retry=None).to_dict()
    if pending:
        ref = pending.get("reference")
        if not isinstance(ref, str) or not ref or "/" in ref:
            return "review"
        order = db.collection("mp_mac_orders").document(ref).get(timeout=3, retry=None).to_dict() or {}
        binding = order.get("binding") or {}
        if (binding.get("seller_id") != seller or binding.get("installation_id") != ident
                or binding.get("app") != device["app"] or binding.get("mac") != device["mac"]
                or order.get("review_required")):
            return "review"
        return {"reserved":"started","bound":"pending"}.get(order.get("status"), "review")
    query = db.collection("mp_mac_receipts").where("installation_id","==",ident).limit(51)
    found = []
    for i,snap in enumerate(query.stream(timeout=3, retry=None)):
        if i >= 50:
            return "review"
        r = snap.to_dict()
        if (r.get("seller_id") == seller and r.get("installation_id") == ident
                and r.get("provider") == "mercadopago" and r.get("environment") == "production"
                and type(r.get("verified_at")) is int and r["verified_at"] > 0):
            found.append(r)
    if not found:
        return "none"
    last = max(found, key=lambda r:r["verified_at"])
    if (last.get("settlement")=="review" or device.get("license_kind")!="paid"
            or not device.get("expires_at") or last.get("expires_at")!=device["expires_at"]):
        return "review"
    return "recorded"


def diagnose(seller, private, client_id):
    from mac_commercial_client import create_commercial_client
    sources = {}
    with closing(create_commercial_client()) as db:
        rows = merge(db,seller,private,sources=sources)
        row = next((r for r in rows if r["id"]==client_id),None)
        if not row or not row.get("commercial"):
            return row
        source = sources.get((row["app"],row["mac"]))
        if not source:
            return dict(row,payment="review")
        ident,device = source
        try:
            payment = _payment_check(db,seller,ident,device)
        except Exception:
            payment = "unavailable"
        return dict(row,payment=payment,recovery_pending=bool(device.get("recovery_pending")))
