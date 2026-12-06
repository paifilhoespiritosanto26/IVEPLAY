"""Limited real catalog snapshot. Not a full database backup or restore service."""
import json
import re
import time
from google.cloud import firestore
from drive_founder_access import require_drive_founder

SCHEMA = "iveplay.catalog-metadata.v1"
MAX_BYTES = 512 * 1024

def catalog_snapshot(db, session):
    now = int(time.time())
    @firestore.transactional
    def read(tx):
        require_drive_founder(db, tx, session, now)
        rows = []
        for doc in db.collection("app_catalog").limit(501).stream(transaction=tx):
            row = doc.to_dict() or {}
            if len(rows) >= 500:
                raise ValueError("Catalog backup limit exceeded")
            ident, name, version, published = doc.id, row.get("name"), row.get("version", ""), row.get("published", False)
            if (not re.fullmatch(r"[a-z][a-z0-9_-]{1,63}", ident)
                    or not isinstance(name, str) or not 1 <= len(name) <= 100
                    or not isinstance(version, str) or len(version) > 40
                    or type(published) is not bool):
                raise ValueError("Invalid catalog metadata")
            rows.append({"id": ident, "name": name, "version": version, "published": published})
        return sorted(rows, key=lambda row: row["id"])
    rows = read(db.transaction())
    payload = json.dumps({"schema": SCHEMA, "created_at": now, "apps": rows},
                         ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise ValueError("Catalog snapshot too large")
    return payload
