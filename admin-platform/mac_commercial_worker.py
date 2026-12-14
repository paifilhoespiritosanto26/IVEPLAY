"""Bounded commercial inbox processing pass. Not started by the panel.

Each stage rechecks its own commercial boundary and transaction invariants.
A cursor per state avoids starving later events when an early event needs review.
The caller must retain returned cursors between passes.
"""
import os
import re
import logging
from google.cloud import firestore
from mac_commercial_preflight import verify_commercial_configuration
from mac_commercial_reconciliation import reconcile_commercial_mac_event
from mac_commercial_fulfillment import fulfill_commercial_mac_event

logger = logging.getLogger(__name__)
STAGES = ("pending_verification", "verified")


def process_commercial_inbox(client, cursors=None, limit=10):
    if (os.environ.get("IVEPLAY_COMMERCIAL_WORKER_ENABLED") != "yes"
            or os.environ.get("IVEPLAY_COMMERCIAL_WORKER_READY") != "yes"
            or os.environ.get("IVEPLAY_COMMERCIAL_MAC_ENABLED") != "yes"):
        return {"status":"disabled"}
    verify_commercial_configuration(os.environ,client)
    if any(os.environ.get(k)!="yes" for k in (
            "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
            "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED")):
        return {"status":"disabled"}
    if type(limit) is not int or not 1<=limit<=25:
        raise ValueError("Invalid worker limit")
    cursors={} if cursors is None else cursors
    if (not isinstance(cursors,dict) or any(k not in STAGES or
            (v is not None and (not isinstance(v,str) or not re.fullmatch(r"[a-f0-9]{64}",v)))
            for k,v in cursors.items())):
        raise ValueError("Invalid worker cursor")
    next_cursors={}
    counts={}
    collection=client.collection("commercial_mac_inbox")
    for state in STAGES:
        query=collection.where(filter=firestore.FieldFilter("status","==",state)).order_by("__name__")
        cursor=cursors.get(state)
        if cursor:
            query=query.start_after({"__name__":collection.document(cursor)})
        rows=list(query.limit(limit).stream(timeout=20))
        next_cursors[state]=rows[-1].id if len(rows)==limit else None
        for row in rows:
            try:
                if state=="pending_verification":
                    result=reconcile_commercial_mac_event(client,row.id)
                    if result.get("status")=="verified":
                        # The fulfillment stage also re-reads from Asaas.
                        result=fulfill_commercial_mac_event(client,row.id)
                else:
                    result=fulfill_commercial_mac_event(client,row.id)
                status=result.get("status")
                if status not in ("fulfilled","verified","disabled","unmatched","unchanged",
                                  "not_verified","manual_review","changed_retry"):
                    status="unexpected"
            except Exception as exc:
                logger.warning("Commercial inbox stage failed (%s)",type(exc).__name__)
                status="retry"
            counts[status]=counts.get(status,0)+1
    return {"status":"processed","counts":counts,"cursors":next_cursors}
