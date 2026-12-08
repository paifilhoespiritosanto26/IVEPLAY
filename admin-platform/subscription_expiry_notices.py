"""Prepare deduplicated monthly subscription reminders; scheduling is separate."""
import hashlib
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from google.cloud import firestore
import firestore_auth as auth

DAYS = (7, 3, 1, 0)
ZONE = ZoneInfo("America/Sao_Paulo")

def reminder_days(expiry, now):
    return (datetime.fromtimestamp(expiry, ZONE).date() -
            datetime.fromtimestamp(now, ZONE).date()).days

def create_reminder(client, account_id, now=None):
    now = int(time.time()) if now is None else now
    subscription = client.collection("reseller_subscriptions").document(account_id)
    @firestore.transactional
    def apply(tx):
        row = subscription.get(transaction=tx).to_dict() or {}
        expiry = row.get("paid_until")
        if row.get("account_id") != account_id or type(expiry) is not int or expiry <= now:
            return False
        days = reminder_days(expiry, now)
        if days not in DAYS:
            return False
        try:
            account = auth.account_chain(client, tx, account_id, now)[account_id]
        except auth.AuthError:
            return False
        if account.get("mode") != "monthly" or account.get("expires_at") != expiry:
            return False
        key = hashlib.sha256(f"expiry:{account_id}:{expiry}:{days}".encode()).hexdigest()
        notice = client.collection("notification_inboxes").document(account_id).collection("items").document(key)
        if notice.get(transaction=tx).exists:
            return False
        body = {7:"Sua assinatura vence em 7 dias.",3:"Sua assinatura vence em 3 dias.",1:"Sua assinatura vence amanhã.",0:"Sua assinatura vence hoje."}[days]
        tx.create(notice, {"title":"Aviso de vencimento","body":body,"category":"renewals","created_at":now,"read":False,"push_pending":False})
        return days
    days = apply(client.transaction())
    created = days is not False
    if created:
        try:
            from notification_fcm import send_notice
            delivery = send_notice(client, account_id, "renewals", notice_kind=f"expiry_{days}")
            if not delivery.get("sent", 0):
                import logging
                logging.getLogger(__name__).warning("expiry_push_not_delivered enabled=%s diagnostics=%s", delivery.get("enabled", False), delivery.get("diagnostics", {}))
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("expiry_push_failed type=%s", type(exc).__name__)
    return created

def scan_due_reminders(client, now=None, limit=100, after=None):
    """Process a bounded page; caller controls scheduling and pagination."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("Invalid scan limit")
    now = int(time.time()) if now is None else now
    query = client.collection("reseller_subscriptions").where(
        filter=firestore.FieldFilter("paid_until", ">", now)).where(
        filter=firestore.FieldFilter("paid_until", "<=", now + 8 * 86400)).order_by("paid_until").order_by("__name__")
    if after is not None:
        query = query.start_after(after)
    docs = list(query.limit(limit).stream())
    created = 0
    failed = 0
    for doc in docs:
        try:
            created += int(create_reminder(client, doc.id, now))
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("expiry_reminder_record_failed type=%s", type(exc).__name__)
            failed += 1
    return {"scanned": len(docs), "created": created, "failed": failed,
            "next_cursor": docs[-1] if len(docs) == limit else None}
