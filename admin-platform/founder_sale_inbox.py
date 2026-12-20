"""Read commercial notices only. Never mirror business records into the pilot."""
import hashlib
import logging
import os
import re
from contextlib import closing

PREFIX = "sale_"
LIMIT = 50


def binding(ident, actor):
    # Explicitly pinned pair. Equal names, email or role alone prove nothing.
    if (os.getenv("IVEPLAY_FOUNDER_SALE_INBOX") != "yes"
            or actor.get("source") == "hosted_panel_sandbox_login"
            or actor.get("role") != "super_admin" or actor.get("status") != "active"
            or actor.get("parent_id") is not None
            or ident != os.getenv("IVEPLAY_INBOX_PANEL_FOUNDER_ID")):
        return None
    seller = os.getenv("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID", "")
    return seller if re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller) else None


def sale_items(db, seller):
    owner = db.collection("accounts").document(seller).get(timeout=3, retry=None).to_dict() or {}
    if (owner.get("role") != "super_admin" or owner.get("status") != "active"
            or owner.get("parent_id") is not None or owner.get("expires_at") is not None
            or owner.get("source") == "hosted_panel_sandbox_login"):
        return []
    inbox = db.collection("notification_inboxes").document(seller).collection("items")
    candidates = {}
    for snap in inbox.order_by("created_at", direction="DESCENDING").limit(LIMIT).stream(timeout=3, retry=None):
        row = snap.to_dict() or {}
        if (re.fullmatch("[0-9a-f]{64}", snap.id) and row.get("environment") == "production"
                and row.get("category") == row.get("notice_kind") == "sales"
                and row.get("fulfillment_id") == snap.id
                and type(row.get("created_at")) is int and row["created_at"] > 0):
            candidates[snap.id] = row
    if not candidates:
        return []
    refs = [db.collection("activation_sales").document(key) for key in candidates]
    items = {}
    for snap in db.get_all(refs, timeout=3, retry=None):
        sale = snap.to_dict() or {}
        if (snap.id not in candidates or sale.get("seller_id") != seller
                or sale.get("event_id") != snap.id):
            continue
        row = candidates[snap.id]
        key = PREFIX + hashlib.sha256((seller + ":" + snap.id).encode()).hexdigest()
        items[key] = dict(id=key, category="sales", title="Pagamento PIX confirmado",
                          body="Uma venda de licença IVEPLAY foi concluída.",
                          created_at=row["created_at"], read=row.get("read") is True)
    return list(items.values())


def recent(seller):
    if not seller:
        return []
    from mac_commercial_client import create_commercial_client
    with closing(create_commercial_client()) as db:
        return sale_items(db, seller)


def markers(private, ident):
    return private.collection("panel_sale_reads").document(ident).collection("items")


def combined(private, ident, seller, rows):
    if not seller:
        return rows
    try:
        extra = recent(seller)
        if not extra:
            return rows
        col = markers(private, ident)
        seen = {doc.id for doc in private.get_all(
            [col.document(item["id"]) for item in extra], timeout=3, retry=None) if doc.exists}
        merged = {row["id"]: row for row in rows}
        for item in extra:
            item["read"] = item["read"] or item["id"] in seen
            merged[item["id"]] = item
        return sorted(merged.values(), key=lambda row: row["created_at"], reverse=True)[:LIMIT]
    except Exception as exc:
        logging.warning("Founder sale inbox unavailable (%s)", type(exc).__name__)
        return rows


def split_ids(ids):
    commercial = {key for key in ids if re.fullmatch(PREFIX + "[0-9a-f]{64}", key)}
    return set(ids) - commercial, commercial
