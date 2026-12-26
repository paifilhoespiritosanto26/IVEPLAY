"""Short-lived operator check of one reported installation. Read only, no HTTP route."""
import logging
import os
import re

from google.cloud import firestore

from catalog_checkout import founder, require
from firestore_auth import ref
from firestore_devices import APPS, digest

logger = logging.getLogger(__name__)
FIELDS = ["app", "trial_started_at", "expires_at", "blocked", "retired", "archived_at",
          "license_kind", "recovery_pending", "transferred_from", "transferred_to", "recovered_to"]


def trial_history(client, tx, row, now):
    hint = row.get("registration_hint_index_id")
    if not re.fullmatch("[0-9a-f]{64}", hint or ""):
        return "unknown"
    marker = ref(client, "registration_hint_index", hint).get(transaction=tx).to_dict() or {}
    if marker.get("app") != row["app"]:
        return "inconsistent"
    start, end = marker.get("trial_started_at"), marker.get("trial_expires_at")
    if type(start) is int and type(end) is int and 0 < start <= now and end - start == 259200:
        return "trial_expired" if end <= now else "trial_running"
    if marker != {"app": row["app"]}:
        return "review"
    query = client.collection("installations").where(
        filter=firestore.FieldFilter("registration_hint_index_id", "==", hint)).select(FIELDS).limit(9)
    records = [s.to_dict() for s in query.stream(transaction=tx)]
    if not records or len(records) >= 9 or any(item.get("app") != row["app"] for item in records):
        return "review"
    if any(any(item.get(k) for k in FIELDS[1:]) for item in records):
        return "other_history"
    return "no_trial_recorded"


def inspect(repo, index, now):
    client = repo.catalog_client

    @firestore.transactional
    def read(tx):
        root, _ = founder(client, tx, now)
        record = ref(client, "device_macs", index).get(transaction=tx).to_dict() or {}
        ident = record.get("id")
        require(re.fullmatch("[0-9a-f]{32}", ident or ""), "device_index")
        fields = FIELDS + ["mac","owner_id","registration_hint_index_id","repeat_registration"]
        row = ref(client, "installations", ident).get(transaction=tx, field_paths=fields).to_dict() or {}
        require(row.get("app") in APPS and row.get("owner_id") in (None, root)
                and digest(row["app"]+":"+row["mac"]) == index, "device_match")
        history = trial_history(client, tx, row, now)
        activity = []
        for kind in ("trial", "calendar"):
            activity.append(ref(client, "stream_mailboxes", ident+"_"+kind).get(
                transaction=tx, field_paths=["order"]).exists)
        return ident, row.get("repeat_registration") is True, history, activity

    ident, repeated, history, activity = read(client.transaction())

    def check(tx):
        return ref(repo.client, "installations", ident).get(transaction=tx, field_paths=["app"]).exists
    bound = repo._run(check)
    logger.warning("catalog_trial repeat=%s history=%s linked=%s channel_request=%s monthly_request=%s",
                   repeated, history, bound, *activity)


def run(repo):
    scope = os.getenv("IVEPLAY_CATALOG_TRIAL_CHECK", "")
    match = re.fullmatch(r"([0-9]{10}):([a-f0-9]{64})", scope)
    now = int(repo.clock())
    if not match or not 0 < int(match[1]) - now <= 900:
        return
    try:
        inspect(repo, match[2], now)
    except Exception as exc:
        logger.warning("catalog_trial unavailable=%s", type(exc).__name__)
