"""One authorized legacy pilot top-up, independent of hosted license checks."""
import logging
import os
import random
import time

from google.api_core.exceptions import Aborted

from google.cloud import firestore

log = logging.getLogger(__name__)
RECEIPT = "private_pilot_replenishment_20261227_v1"
UNITS = 2000


def _replenish(client):
    system = client.collection("system")
    doc = system.document("private_pilot_budget_v1")
    receipt = system.document(RECEIPT)
    guard = system.document("homologation_guard")

    @firestore.transactional
    def apply(tx):
        if receipt.get(transaction=tx, timeout=3, retry=None).exists:
            return "already_applied"
        marker = guard.get(transaction=tx, timeout=3, retry=None).to_dict()
        if (marker != {"purpose":"iveplay-homologation","project":"iveplay",
                       "database":"(default)","synthetic_data_only":True}
                or marker.get("synthetic_data_only") is not True):
            return "guard_refused"
        row = doc.get(transaction=tx, timeout=3, retry=None).to_dict()
        if (not isinstance(row, dict) or row.get("enabled") is not True
                or type(row.get("remaining")) is not int or row["remaining"] != 0):
            return "not_empty_or_disabled"
        tx.update(doc, {"remaining": UNITS})
        tx.create(receipt, {"previous": 0, "added": UNITS, "after": UNITS,
                            "applied_at": firestore.SERVER_TIMESTAMP})
        return "applied"

    # Two simultaneous starts may time out on the same lock. Stagger
    # retries and re-read the receipt in a fresh transaction each time.
    for attempt in range(3):
        try:
            return apply(client.transaction(max_attempts=1))
        except ValueError as exc:
            if not isinstance(exc.__cause__, Aborted) or attempt == 2:
                raise
            time.sleep(random.uniform(0.05, 0.35) * (2 ** attempt))


def run_once(client):
    if (os.environ.get("RENDER_SERVICE_ID") != "srv-dcai0f5g1s2s73b6jcug"
            or os.environ.get("FIRESTORE_EMULATOR_HOST")
            or client.project != "iveplay"
            or getattr(client, "_database_string", "") != "projects/iveplay/databases/(default)"):
        return
    try:
        outcome = _replenish(client)
        snapshot = client.collection("system").document("private_pilot_budget_v1").get(
            timeout=3, retry=None).to_dict() or {}
        value = snapshot.get("remaining")
        log.warning("legacy_pilot_topup result=%s remaining=%s", outcome,
                    value if type(value) is int else "unknown")
    except Exception as exc:
        log.warning("legacy_pilot_topup failed type=%s", type(exc).__name__)
