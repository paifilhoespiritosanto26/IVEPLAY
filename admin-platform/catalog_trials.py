"""First three-day app trial for verified catalog registrations predating the offer."""
import logging
import hmac
import os
import re
import time

from google.cloud import firestore

from catalog_checkout import check_indexes, founder
from firestore_auth import ref
from firestore_devices import APPS, authenticated_device, digest, state

logger = logging.getLogger(__name__)
FIELDS = ["app", "trial_started_at", "expires_at", "blocked", "retired", "archived_at",
          "license_kind", "recovery_pending", "transferred_from", "transferred_to", "recovered_to",
          "referral_code", "recovered_from", "founder_authorized_at"]
DURATION = 3 * 86400


def trial_history(client, tx, row, now):
    hint = row.get("registration_hint_index_id")
    if not re.fullmatch("[0-9a-f]{64}", hint or ""):
        return "unknown"
    marker = ref(client, "registration_hint_index", hint).get(transaction=tx).to_dict() or {}
    if marker.get("app") != row["app"]:
        return "inconsistent"
    start, end = marker.get("trial_started_at"), marker.get("trial_expires_at")
    if type(start) is int and type(end) is int and 0 < start <= now and end - start == DURATION:
        return "trial_expired" if end <= now else "trial_running"
    if marker != {"app": row["app"]}:
        return "review"
    # Older registrations stored only the app in this index. A previous pilot or
    # manual grant may still exist on the installation even with a blank index.
    query = client.collection("installations").where(
        filter=firestore.FieldFilter("registration_hint_index_id", "==", hint)).select(FIELDS).limit(9)
    records = [s.to_dict() for s in query.stream(transaction=tx)]
    if not records or len(records) >= 9 or any(item.get("app") != row["app"] for item in records):
        return "review"
    if any(item.get("blocked") is not False or item.get("trial_started_at") is not None
           or item.get("expires_at") is not None or any(item.get(k) for k in FIELDS[1:]) for item in records):
        return "other_history"
    return "no_trial_recorded"


def candidate(row, root):
    return (row.get("app") in APPS and row.get("owner_id") in (None, root)
            and re.fullmatch(r"02(?::[0-9A-F]{2}){5}", row.get("mac") or "") is not None
            and row.get("trial_restricted") is True and type(row.get("repeat_registration")) is bool
            and row.get("blocked") is False and row.get("trial_started_at") is None
            and row.get("expires_at") is None and not any(row.get(k) for k in FIELDS[1:]))


def authorized_resume(client, tx, target, now):
    """An operator may approve one exact pair. The shared hint is never a credential."""
    scope = re.fullmatch(r"([0-9]{10}):([a-f0-9]{64})", os.getenv("IVEPLAY_CATALOG_TRIAL_RESUME", ""))
    if (not scope or not 0 < int(scope[1])-now <= DURATION
            or target.get("repeat_registration") is not True or target.get("owner_id") is not None
            or not candidate(target, None)):
        return
    hint = target.get("registration_hint_index_id")
    if not re.fullmatch("[a-f0-9]{64}",hint or ""):
        return
    marker = ref(client,"registration_hint_index",hint).get(transaction=tx).to_dict() or {}
    start, end = marker.get("trial_started_at"), marker.get("trial_expires_at")
    if (marker.get("app") != target["app"] or type(start) is not int or type(end) is not int
            or end-start != DURATION or not 0 < start <= now < end
            or not start <= target.get("created_at",0) <= now or marker.get("resumed")):
        return
    candidates = client.collection("installations").where(
        filter=firestore.FieldFilter("registration_hint_index_id","==",hint)).select(
            ["trial_started_at", "license_kind", "expires_at"]).limit(9)
    rows = list(candidates.stream(transaction=tx))
    active = [s.id for s in rows if s.to_dict().get("trial_started_at") == start
              and s.to_dict().get("license_kind") == "trial" and s.to_dict().get("expires_at") == end]
    if len(rows)>=9 or len(active)!=1 or active[0]==target["id"]:
        return
    pair=digest(":".join([active[0],target["id"],target["app"],target["mac"]]))
    if not hmac.compare_digest(pair,scope[2]):
        return
    source=ref(client,"installations",active[0]).get(transaction=tx).to_dict()
    if (not source or source.get("id")!=active[0] or source.get("app")!=target["app"]
            or source.get("owner_id") is not None or source.get("blocked") is not False
            or source.get("trial_restricted") is not True or source.get("key_hash")==target.get("key_hash")
            or any(source.get(k) for k in ("retired","archived_at","recovery_pending",
                    "transferred_from","transferred_to","referral_code","founder_authorized_at"))):
        return
    check_indexes(client,tx,source)
    check_indexes(client,tx,target)
    return source


def start_missing(client, ident, key, local):
    """Only the current authenticated installation may consume the unused offer."""
    @firestore.transactional
    def apply(tx):
        now = int(time.time())
        doc, row = authenticated_device(client, tx, ident, key)
        current = state(row, now)
        if (row.get("id") != ident or row["app"] != local["app"] or row["mac"] != local["mac"]
                or current["active"] or current["blocked"] or current["recovery_pending"]):
            return current, False
        history = trial_history(client, tx, row, now)
        if history == "trial_running":
            source = authorized_resume(client, tx, row, now)
            if not source:
                return current, False
            root, _ = founder(client, tx, now)
            start, end = source["trial_started_at"], source["expires_at"]
            # Move only the remaining app trial. Both MACs, both keys, all paid
            # entitlements and all channel mailboxes stay where they were.
            grant = dict(license_kind="trial",trial_started_at=start,expires_at=end,
                         transferred_from=source["id"])
            tx.update(ref(client,"installations",source["id"]),dict(expires_at=now,transferred_to=ident))
            tx.update(doc,grant)
            tx.update(ref(client,"registration_hint_index",row["registration_hint_index_id"]),{"resumed":True})
            tx.create(ref(client,"audit_events","app_trial_"+ident),dict(actor_id=root,
                action="client.trial_resume",source_id=source["id"],target_id=ident,
                created_at=now,expires_at=end))
            return state({**row,**grant},now), "resumed"
        if history != "no_trial_recorded":
            return current, False
        root, _ = founder(client, tx, now)
        if not candidate(row, root):
            return current, False
        check_indexes(client, tx, row)
        # The common marker serializes concurrent attempts even with different
        # installation keys. Never take over another installation or extend a trial.
        marker = ref(client, "registration_hint_index", row["registration_hint_index_id"])
        tx.update(marker, dict(trial_started_at=now, trial_expires_at=now+DURATION))
        grant = dict(license_kind="trial", trial_started_at=now, expires_at=now+DURATION)
        tx.update(doc, grant)
        return state({**row, **grant}, now), True

    # Re-authenticate and reread the shared trial marker after a lock conflict.
    from firestore_contention import retry_conflict
    result, started = retry_conflict(lambda: apply(client.transaction()))
    if started == "resumed":
        logger.warning("catalog_trial resumed=true")
    elif started:
        logger.warning("catalog_trial first_started=true")
    return result
