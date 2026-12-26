"""First three-day app trial for verified catalog registrations predating the offer."""
import logging
import re
import time

from google.cloud import firestore

from catalog_checkout import check_indexes, founder
from firestore_auth import ref
from firestore_devices import APPS, authenticated_device, state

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
        if trial_history(client, tx, row, now) != "no_trial_recorded":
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

    result, started = apply(client.transaction())
    if started:
        logger.warning("catalog_trial first_started=true")
    return result
