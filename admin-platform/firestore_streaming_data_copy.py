"""Emulator-only collection copy. No deletes, no production migration."""
import os
import re
from google.cloud import firestore

COLLECTIONS = (
    ("iptv_offers", "streaming_offers"),
    ("iptv_supplier_drafts", "streaming_supplier_drafts"),
    ("iptv_trials", "streaming_trials"),
)

def copy_streaming_records(client):
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not re.fullmatch(r"demo-iveplay(?:-[a-f0-9]{12})?", client.project):
        raise RuntimeError("Disposable emulator required")
    report = {}
    for source, target in COLLECTIONS:
        counts = {"copied": 0, "unchanged": 0, "conflicts": 0}
        for snapshot in client.collection(source).stream():
            destination = client.collection(target).document(snapshot.id)
            data = snapshot.to_dict()
            @firestore.transactional
            def apply(tx):
                existing = destination.get(transaction=tx)
                if existing.exists:
                    return "unchanged" if existing.to_dict() == data else "conflicts"
                tx.create(destination, data)
                return "copied"
            counts[apply(client.transaction())] += 1
        report[target] = counts
    return report
