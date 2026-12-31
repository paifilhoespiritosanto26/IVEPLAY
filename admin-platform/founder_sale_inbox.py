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


APPS = {"original": "ORIGINAL", "pro": "PRO", "premium": "PREMIUM", "ultra_hd": "ULTRA HD"}


def pinned(db, ident, tx=None):
    lock = db.collection("system").document("super_admin")
    return lock.get(transaction=tx, timeout=3, retry=None).to_dict() == {"account_id": ident}


def panel_binding(db, tx, ident, actor):
    seller = binding(ident, actor)
    if seller and pinned(db, ident, tx):
        return seller
    from commercial_resellers import identity,roots
    candidate=identity(ident,actor,private=db,tx=tx)
    if candidate and os.getenv("IVEPLAY_FOUNDER_SALE_INBOX")=="yes" and pinned(db,roots()[0],tx):
        return candidate
    return None


def batch(db, name, ids):
    refs = [db.collection(name).document(key) for key in set(ids)]
    if not refs:
        return {}
    return {doc.id: doc.to_dict() or {} for doc in db.get_all(refs, timeout=3, retry=None)}


def verified_labels(db, seller, candidates, snapshots=None):
    # Join by immutable fulfillment ID, never by current MAC or display name.
    from mac_license_transition_preflight import MacTransitionError, preflight_mac_transition
    sales = batch(db, "activation_sales", candidates)
    events = batch(db, "credit_events", candidates)
    eligible = {}
    for fid in candidates:
        sale, event = sales.get(fid, {}), events.get(fid, {})
        pid, oid = event.get("payment_id"), event.get("order_id")
        if (sale.get("seller_id") != seller or sale.get("event_id") != fid
                or event.get("actor_id") != seller or event.get("seller_id") != seller
                or event.get("action") != "activation"
                or sale.get("installation_id") != event.get("installation_id")
                or sale.get("sale_cents") != event.get("amount_cents")
                or sale.get("plan_months") != event.get("plan_months")
                or not isinstance(pid, str) or not re.fullmatch("pay_[A-Za-z0-9_-]{1,100}", pid)
                or pid.startswith("pay_fixture_")
                or hashlib.sha256(("mac-production:" + pid).encode()).hexdigest() != fid
                or not isinstance(oid, str) or not re.fullmatch("[0-9a-f]{64}", oid)):
            continue
        eligible[fid] = (oid, pid)
    orders = batch(db, "commercial_mac_orders", (pair[0] for pair in eligible.values()))
    receipts = batch(db, "commercial_mac_receipts", (pair[1] for pair in eligible.values()))
    for fid, (oid, pid) in eligible.items():
        order, receipt = orders.get(oid, {}), receipts.get(pid, {})
        app = order.get("app")
        if (not isinstance(app, str) or app not in APPS or order.get("order_id") != oid
                or order.get("status") != "fulfilled" or order.get("fulfillment_id") != fid
                or order.get("billing_type") != "PIX" or order.get("currency") != "BRL"):
            continue
        try:
            # Reuse the replay checks against the terms verified before settlement.
            # The original document must already be fulfilled and is never written.
            preflight_mac_transition(events[fid], dict(order, status="payment_verified"),
                                     receipt, prior_event=events[fid])
        except MacTransitionError:
            continue
        if snapshots is not None:
            from founder_details import snapshot
            event = events[fid]
            snapshots[fid] = snapshot(order, event.get("created_at"), event.get("expires_at"),
                                      order.get("amount_cents"))
        yield fid, APPS[app]


def sale_items(db, seller):
    from commercial_resellers import owner_valid
    if not owner_valid(db,seller):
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
    items = {}
    from founder_details import display
    snapshots = {}
    for fid, label in verified_labels(db, seller, candidates, snapshots):
        view = display("license_pix", snapshots.get(fid))
        row = candidates[fid]
        key = PREFIX + hashlib.sha256((seller + ":" + fid).encode()).hexdigest()
        items[key] = dict(id=key, category="sales", title="Pagamento PIX confirmado",
                          body=(view["title"] + " • " + view["body"] if view else
                                f"Venda de licença IVEPLAY {label} concluída."),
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
