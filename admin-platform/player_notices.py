"""Private account inbox for verified catalog events. Never post tokens or customer data."""
from founder_details import snapshot, display
import hashlib
import logging
import os
import re
import time

from google.cloud import firestore
import firestore_auth as auth
from firestore_contention import retry_conflict
import notification_fcm as fcm

log = logging.getLogger(__name__)
TYPES = {"player_registered":"customers", "stream_trial_ready":"sales",
         "stream_paid":"sales", "stream_month_ready":"sales", "stream_review":"sales"}


def root(db, tx=None):
    owner = (auth.ref(db,"system","super_admin").get(transaction=tx).to_dict() or {}).get("account_id")
    return owner if isinstance(owner,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}",owner) else None


def items(db, owner):
    return db.collection("notification_inboxes").document(owner).collection("items")


def record(db, tx, owner, kind, key, now, source=None, expiry=None, *, attributed=False):
    """Enqueue inside the business transaction. Only the first registration counts."""
    if not owner:
        return
    title, body = fcm.NOTICE_TEXT[kind]
    details = snapshot(source or {}, now, expiry)
    view = display(kind, details)
    if view:
        body = view["title"] + " • " + view["body"]
    prefix = "player_" if kind == "player_registered" else "delivered_"
    if kind == "stream_paid":
        # Separate from the delivery and review IDs for this same order.
        prefix = "confirmed_"
    event_id = ("review_" + key if kind == "stream_review" else
                prefix + hashlib.sha256((kind+":"+key).encode()).hexdigest())
    if attributed:
        tx.set(db.collection("panel_trial_push_queue").document(event_id),
               {"owner":owner,"created_at":now})
    tx.set(items(db,owner).document(event_id),dict(title=title, body=body, category=TYPES[kind],
           created_at=now, read=False, notice_kind=kind, details=details, push_pending=True, player_delivery="pending"))


def dispatch(db, owner, ref, *, marker=None):
    """Claim before sending, without replaying an uncertain delivery."""
    @firestore.transactional
    def claim(tx):
        current = ref.get(transaction=tx).to_dict() or {}
        kind = current.get("notice_kind")
        now = int(time.time())
        if ref.path!=items(db,owner).document(ref.id).path:
            return
        if marker is not None:
            source=marker.get(transaction=tx).to_dict() or {}
            if source.get("owner")!=owner or marker.id!=ref.id or kind!="player_registered":
                return
        elif root(db,tx)!=owner:
            return
        if (current.get("player_delivery")!="pending" or kind not in TYPES
                or current.get("category")!=TYPES[kind]):
            return
        from panel_push_scope import authorized
        try:
            actor=auth.account_chain(db,tx,owner,now)[owner]
            eligible=authorized(db,tx,owner,actor,now)
        except auth.AuthError:
            eligible=False
        if marker is not None:
            tx.delete(marker)
        if not eligible:
            tx.update(ref,dict(push_pending=False,player_delivery="skipped"))
            return
        skip = current.get("read") or not 0 <= now-current.get("created_at",0) <= 600
        tx.update(ref,dict(push_pending=False, player_delivery="skipped" if skip else "claimed"))
        return None if skip else (kind, current.get("details"))

    # Only retry aborted database claims, never the external push.
    claimed = retry_conflict(lambda: claim(db.transaction()))
    if not claimed:
        return
    kind, details = claimed
    try:
        result = fcm.send_notice(db,owner,TYPES[kind],notice_kind=kind, details=details)
        status = ("accepted" if result.get("sent",0) else
                  "undelivered" if result.get("enabled") else "disabled")
        reason = sorted((result.get("diagnostics") or {}).keys())
        log.warning("player_push kind=%s status=%s reasons=%s",kind,status,reason)
    except Exception as exc:
        status = "uncertain"
        log.warning("player_push kind=%s status=uncertain error=%s",kind,type(exc).__name__)
    ref.update(dict(player_delivery=status))


def drain(db):
    # Only a server-created trial marker can schedule a seller delivery.
    for entry in db.collection("panel_trial_push_queue").order_by("created_at").limit(20).stream():
        try:
            recipient=entry.to_dict()["owner"]
            dispatch(db,recipient,items(db,recipient).document(entry.id),marker=entry.reference)
        except Exception as exc:
            log.warning("panel_trial_push unavailable=%s",type(exc).__name__)
    owner = root(db)
    if not owner:
        return
    batch = items(db,owner).where(filter=firestore.FieldFilter(
        "player_delivery","==","pending")).limit(20)
    for doc in list(batch.stream()):
        try:
            dispatch(db,owner,doc.reference)
        except Exception as exc:
            log.warning("player_push unavailable=%s",type(exc).__name__)


def inspect_receipt(db, owner):
    """Temporary, read-only confirmation of one customer-reported order."""
    scope = re.fullmatch(r"(\d{10}):(\d{10}):([a-f0-9]{64})",os.getenv("IVEPLAY_RECEIPT_CHECK",""))
    now = int(time.time())
    if not scope or not 0 < int(scope[1])-now <= 900 or not 0 <= now-int(scope[2]) < 86400:
        return
    from streaming_center import orders
    from stream_mobile import mailbox
    at = int(scope[2])
    candidates = orders(db,owner).where(filter=firestore.FieldFilter("created_at",">=",at-40)).where(
        filter=firestore.FieldFilter("created_at","<=",at+40)).limit(10)
    for snap in candidates.stream():
        order = snap.to_dict()
        ident = order.get("installation")
        if (not isinstance(ident,str) or hashlib.sha256(("receipt:"+ident).encode()).hexdigest()!=scope[3]
                or order.get("kind") != "trial" or order.get("cents") != 0
                or order.get("automatic") is not True or order.get("mobile") is not True):
            continue
        box = mailbox(db,ident,"trial").get().to_dict() or {}
        sealed = bool(box.get("order")==snap.id and box.get("owner")==owner and box.get("sealed"))
        issued = order.get("state")=="done" and order.get("sigma_state")=="issued"
        end = order.get("expires_at",0)
        native = order.get("trial_hours")==3 and abs(end-order.get("sigma_started",0)-10800)<=300
        log.warning("player_receipt issued=%s sealed=%s three_hours=%s active=%s",issued,sealed,native,end>now)
        return
    log.warning("player_receipt matched=false")


def diagnostics(db):
    """Only readiness flags and counts. No push, no change to permissions."""
    owner = root(db)
    if not owner:
        return
    prefs = db.collection("notification_preferences").document(owner).get().to_dict() or {}
    categories = prefs.get("categories") or {}
    log.warning("player_settings send=%s registry=%s web=%s opted_in=%s customers=%s sales=%s",
        os.getenv("IVEPLAY_NOTIFICATION_FCM_SEND")=="yes",
        os.getenv("IVEPLAY_NOTIFICATION_DEVICE_REGISTRY")=="yes",fcm.web_settings()["ready"],prefs.get("enabled") is True,
        categories.get("customers") is True,categories.get("sales") is True)
    try:
        inspect_receipt(db,owner)
    except Exception as exc:
        log.warning("player_receipt unavailable=%s",type(exc).__name__)
    for category in ("customers","sales"):
        check = fcm.readiness(db,owner,category)
        log.warning("player_devices category=%s eligible=%d candidates=%d reasons=%s",category,
                    check["eligible"],check["candidates"],sorted(check["diagnostics"]))
