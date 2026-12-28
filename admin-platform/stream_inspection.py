"""Read-only check of the one previously reported trial. No customer data in logs."""
from datetime import datetime, timezone
import logging
import re
import time
from urllib.parse import urlsplit

from google.cloud import firestore
from firestore_devices import digest
from firestore_auth import ref
from streaming_center import orders
from stream_mobile import APPS, mailbox, retry_trial
from sigma_fsplay import SigmaError

logger = logging.getLogger(__name__)


def stamp(value):
    if type(value) is int:
        return value
    try:
        dt = datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return int(dt.replace(tzinfo=dt.tzinfo or timezone.utc).timestamp())
    except (ValueError, OverflowError, OSError):
        return 0


def inspect_active_trial(client, owner, previous, now):
    hint = previous.get("registration_hint_index_id")
    if not re.fullmatch("[a-f0-9]{64}",hint or ""):
        return
    marker = ref(client,"registration_hint_index",hint).get().to_dict() or {}
    if marker.get("app")!=previous["app"] or not 0 < marker.get("trial_started_at",0) <= now < marker.get("trial_expires_at",0):
        return
    query=client.collection("installations").where(
        filter=firestore.FieldFilter("registration_hint_index_id","==",hint)).select([
            "app","owner_id","mac","license_kind","trial_started_at","expires_at",
            "blocked","retired","archived_at","recovery_pending"]).limit(9)
    candidates=[]
    docs=list(query.stream())
    if len(docs)>=9:
        return
    for snap in docs:
        row=snap.to_dict()
        if (row.get("app")==marker["app"] and row.get("license_kind")=="trial"
                and row.get("trial_started_at")==marker["trial_started_at"]
                and row.get("expires_at")==marker["trial_expires_at"]
                and row.get("blocked") is False and row.get("owner_id") in (None,owner)
                and not any(row.get(k) for k in ("retired","archived_at","recovery_pending"))):
            candidates.append((snap.id,row))
    if len(candidates)==1:
        ident,row=candidates[0]
        index=digest(row["app"]+":"+row["mac"])
        if ref(client,"device_macs",index).get().to_dict()=={"id":ident}:
            inspect_trial(client,owner,ident,row["app"],row["mac"])


def inspect_trial(client, owner, ident, app, mac):
    @firestore.transactional
    def lookup(tx):
        msg = mailbox(client,ident,"trial").get(transaction=tx,field_paths=["order","owner"]).to_dict() or {}
        key = msg.get("order")
        if msg.get("owner") != owner or not re.fullmatch("[a-f0-9]{32}",key or ""):
            return
        row = orders(client,owner).document(key).get(transaction=tx).to_dict() or {}
        if (row.get("kind") == "trial" and row.get("mobile") is True and row.get("cents") == 0
                and row.get("app") == APPS[app] and row.get("mac") == mac and row.get("installation") == ident):
            if row.get("state") in ("pending","cancelled") and row.get("sigma_http") == 400:
                current = mailbox(client,ident,"trial").get(transaction=tx).to_dict()
                check = retry_trial(client,tx,dict(action="status",app=app,mac=mac,trial_hours="0"),
                                    owner,current,row,int(time.time()))
                logger.warning("stream_inspect refused_400=True retry_available=%s hours=%s",
                               (check or {}).get("status") == "available",(check or {}).get("trial_hours"))
            return row
    row = lookup(client.transaction())
    if not row:
        return
    state = row.get("sigma_state")
    stage = row.get("stage")
    if row.get("state") in ("done","cancelled"):
        logger.warning("stream_inspect closed=%s active=%s provider_issued=%s",
                       row["state"], (row.get("expires_at") or 0)>time.time(), state=="issued")
    logger.warning("stream_inspect automatic=%s pending=%s stage=%s issue=%s",
                   row.get("automatic") is True, row.get("state") == "pending",
                   stage if stage in ("review","new") else "other",
                   state if state in ("issuing","review","issued") else "none")
    if stage != "review" or row.get("state") != "pending" or state not in ("issuing","review"):
        return
    # Correlation by timestamp is diagnostic only. It never authorizes delivery.
    inspect_recent(row)


def inspect_recent(order):
    from sigma_fsplay import _send
    try:
        result, _ = _send("/customers?page=1&per_page=25")
    except SigmaError as exc:
        logger.warning("stream_inspect listing_status=%s", exc.status or "unavailable")
        return
    rows = result.get("data")
    if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):
        logger.warning("stream_inspect listing_format=unknown")
        return
    matches = []
    local_times = []
    seconds = order.get("trial_hours",4) * 3600
    for row in rows:
        when = stamp(row.get("created_at"))
        expires = stamp(row.get("expires_at"))
        if min(abs(when-order["sigma_started"]),abs(expires-order["sigma_started"]-seconds)) <= 45:
            matches.append(row)
        elif (row.get("package_id")==order.get("sigma_package")
              and min(abs(when+10800-order["sigma_started"]),
                      abs(expires+10800-order["sigma_started"]-seconds)) <= 45):
            local_times.append(row)
    if not matches and len(local_times)==1:
        logger.warning("stream_inspect timestamp_offset=brasilia")
        matches=local_times
    logger.warning("stream_inspect listing=%s timestamps=%s near=%s",
                   "present" if rows else "empty", any(stamp(r.get("created_at")) for r in rows),
                   min(2, len(matches)))
    if len(matches) != 1:
        return
    r = matches[0]
    logger.warning("stream_inspect same_package=%s trial=%s active=%s single=%s quoted_duration=%s",
                   r.get("package_id")==order.get("sigma_package"),r.get("is_trial")=="YES",
                   r.get("status")=="ACTIVE",r.get("connections")==1,
                   abs(stamp(r.get("expires_at"))-order["sigma_started"]-seconds)<=300)
    fields = ("package_id","server_id","id","username","password","playlist","m3u_url","m3u","url",
              "playlist_url","m3u_link","expires_at","is_trial","status","connections","is_mag")
    logger.warning("stream_inspect provided_fields=%s", ",".join(k for k in fields if r.get(k)))
    link = r.get("m3u_url") or r.get("playlist") or r.get("playlist_url")
    if isinstance(link,str):
        logger.warning("stream_inspect standard_url=%s",urlsplit(link).path=="/get.php")


def paid_duration_check(client, now):
    """Inspect recent paid holds without logging or storing any customer data.

    A nearby customer is only a diagnostic clue, never proof of ownership.
    """
    from sigma_fsplay import _send
    from sigma_issue import delivery, DeliveryError
    owner = (ref(client, "system", "super_admin").get().to_dict() or {}).get("account_id")
    if not owner:
        return
    queue = orders(client, owner).where(
        filter=firestore.FieldFilter("created_at", ">=", now-86400)).limit(80)
    held = [s for s in queue.stream() if paid_duration_hold(s.to_dict())]
    if len(held) != 1:
        logger.warning("stream_duration recent_holds=%d", len(held))
        return
    snap = held[0]
    order = snap.to_dict()
    receipts = list(client.collection("stream_pix_receipts").where(
        filter=firestore.FieldFilter("order", "==", snap.id)).limit(2).stream())
    verified = (len(receipts) == 1 and receipts[0].get("settlement") == "verified"
                and receipts[0].get("cents") == 2500)
    logger.warning("stream_duration recent_holds=1 verified=%s age_min=%d reference=%s",
                   verified, (now-order["sigma_started"])//60, bool(order.get("sigma_review_id")))
    if not verified:
        return
    result, _ = _send("/customers?page=1&per_page=25")
    rows = result.get("data")
    if not isinstance(rows, list):
        logger.warning("stream_duration listing_format=unknown")
        return
    start = order["sigma_started"]
    options = [r for r in rows if isinstance(r, dict) and r.get("package_id")==order["sigma_package"]]
    nearby = [r for r in options if min(abs(stamp(r.get("created_at")) + offset-start)
                                       for offset in (0,10800,-10800)) <= 60]
    logger.warning("stream_duration same_plan=%d near=%d",len(options),len(nearby))
    if len(nearby) != 1:
        return
    row = nearby[0]
    created, end = stamp(row.get("created_at")), stamp(row.get("expires_at"))
    try:
        delivery(row, dict(id=order["sigma_package"], server_id=row.get("server_id"), kind="calendar"), start)
        validation = "valid"
    except DeliveryError as exc:
        validation = exc.code
    logger.warning("stream_duration start_delta=%d seconds=%d validation=%s link=%s identifier=%s "
                   "expiry_hour_utc=%d updated=%s",
                   created-start, end-created, validation, bool(row.get("m3u_url") or row.get("playlist")),
                   bool(row.get("id")), end//3600%24, stamp(row.get("updated_at")) != created)


def paid_duration_hold(row):
    return (row.get("state") == "pending" and row.get("stage") == "review"
            and row.get("mobile") is True and row.get("automatic") is True
            and row.get("kind") == "calendar" and row.get("paid") is True and row.get("cents") == 2500
            and row.get("sigma_state") == "review" and row.get("sigma_step") == "response"
            and row.get("sigma_http") in (200,201) and row.get("sigma_error") == "duration")
