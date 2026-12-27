"""Short-lived operator check of one reported installation. Read only, no HTTP route."""
import logging
import os
import re

from google.cloud import firestore

from catalog_checkout import founder, require
from app_downloads import DEFAULTS, catalog_defaults
from firestore_auth import ref
from firestore_devices import APPS, digest
from catalog_trials import FIELDS, authorized_resume, candidate, trial_history

logger = logging.getLogger(__name__)


def inspect(repo, index, now):
    client = repo.catalog_client

    @firestore.transactional
    def read(tx):
        root, _ = founder(client, tx, now)
        record = ref(client, "device_macs", index).get(transaction=tx).to_dict() or {}
        ident = record.get("id")
        require(re.fullmatch("[0-9a-f]{32}", ident or ""), "device_index")
        fields = FIELDS + ["mac","owner_id","registration_hint_index_id","repeat_registration","trial_restricted"]
        row = ref(client, "installations", ident).get(transaction=tx, field_paths=fields).to_dict() or {}
        require(row.get("app") in APPS and row.get("owner_id") in (None, root)
                and digest(row["app"]+":"+row["mac"]) == index, "device_match")
        history = trial_history(client, tx, row, now)
        if history == "trial_running" and os.getenv("IVEPLAY_CATALOG_TRIAL_RESUME"):
            target = ref(client, "installations", ident).get(transaction=tx).to_dict()
            ready = authorized_resume(client, tx, target, now) is not None
            logger.warning("catalog_trial resume_eligible=%s", ready)
        activity = []
        for kind in ("trial", "calendar"):
            activity.append(ref(client, "stream_mailboxes", ident+"_"+kind).get(
                transaction=tx, field_paths=["order"]).exists)
        return ident, row.get("repeat_registration") is True, history, activity, candidate(row, root), root, row

    ident, repeated, history, activity, eligible, root, row = read(client.transaction())

    def check(tx):
        return ref(repo.client, "installations", ident).get(transaction=tx, field_paths=["app"]).exists
    bound = repo._run(check)
    # Inspect the same public entry as the panel, without logging the URL or code.
    product = row["app"]
    saved = ref(client, "app_catalog", product).get(
        field_paths=["id","published","version","download_url","downloader_code"]).to_dict()
    entries = catalog_defaults([saved] if saved and saved.get("id")==product else [],False)
    offer = next((entry for entry in entries if entry["id"] == product), {})
    logger.warning("catalog_trial repeat=%s history=%s linked=%s channel_request=%s monthly_request=%s candidate=%s "
                   "saved=%s official=%s outdated_label=%s code_present=%s",
                   repeated, history, bound, *activity, eligible and not bound and history=="no_trial_recorded",
                   bool(saved), bool(offer.get("release_url")),
                   bool(saved and saved.get("version")!=DEFAULTS[product]["version"]),
                   bool(offer.get("downloader_code")))
    if activity[0]:
        from stream_inspection import inspect_trial
        inspect_trial(client, root, ident, row["app"], row["mac"])
    elif history == "trial_running" and not row.get("trial_started_at"):
        # Diagnostic only. After reinstallation the original MAC is not the
        # installation that consumed the one trial. Never grant access by hint.
        from stream_inspection import inspect_active_trial
        inspect_active_trial(client, root, row, now)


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
