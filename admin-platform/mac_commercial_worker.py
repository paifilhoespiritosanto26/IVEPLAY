"""Bounded commercial inbox processing pass. Not started by the panel.

Each stage rechecks its own commercial boundary and transaction invariants.
A cursor per state avoids starving later events when an early event needs review.
The caller must retain returned cursors between passes.
"""
import os
import hashlib
import re
import logging
from google.cloud import firestore
from mac_commercial_preflight import verify_commercial_configuration
from mac_commercial_reconciliation import reconcile_commercial_mac_event
from mac_commercial_fulfillment import fulfill_commercial_mac_event
from panel_sale_push import panel_push_enabled
from mac_commercial_push import dispatch_commercial_sale_notice

logger = logging.getLogger(__name__)
STAGES = ("pending_verification", "verified")
PUSH_STAGE = "commercial_push_pending"


def process_commercial_inbox(client, cursors=None, limit=10):
    if os.environ.get("IVEPLAY_COMMERCIAL_WORKER_ENABLED") != "yes":
        return {"status":"disabled"}
    verify_commercial_configuration(os.environ,client)
    if any(os.environ.get(k)!="yes" for k in (
            "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
            "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED")):
        return {"status":"disabled"}
    if type(limit) is not int or not 1<=limit<=25:
        raise ValueError("Invalid worker limit")
    cursors={} if cursors is None else cursors
    if (not isinstance(cursors,dict) or any(k not in (*STAGES,PUSH_STAGE) or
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
    result={"status":"processed","counts":counts,"cursors":next_cursors}
    if os.environ.get("IVEPLAY_COMMERCIAL_FCM_ENABLED")=="yes" or panel_push_enabled():
        # The financial transaction has already committed. A push failure must
        # never retry a charge or roll back a license or wallet credit.
        try:
            push_counts,push_cursor=process_push_queue(client,collection,cursors.get(PUSH_STAGE),limit)
            result["push_counts"]=push_counts
            next_cursors[PUSH_STAGE]=push_cursor
        except Exception as exc:
            logger.warning("Commercial push queue failed (%s)",type(exc).__name__)
            result["push_counts"]={"retry":1}
            next_cursors[PUSH_STAGE]=cursors.get(PUSH_STAGE)
    return result


def process_push_queue(client,collection,cursor,limit):
    query=collection.where(filter=firestore.FieldFilter(PUSH_STAGE,"==",True)).order_by("__name__")
    if cursor:
        query=query.start_after({"__name__":collection.document(cursor)})
    rows=list(query.limit(limit).stream(timeout=20))
    counts={}
    for row in rows:
        try:
            event=row.to_dict() or {}
            seller,fid,pid,eid=(event.get(k) for k in (
                "commercial_push_seller_id","commercial_push_fulfillment_id","payment_id","event_id"))
            if (event.get(PUSH_STAGE) is not True or event.get("environment")!="production"
                    or event.get("event")!="PAYMENT_RECEIVED" or event.get("status")!="fulfilled"
                    or not isinstance(eid,str)
                    or row.id!=hashlib.sha256(("mac-production-event:"+eid).encode()).hexdigest()
                    or not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)
                    or pid.startswith("pay_fixture_")
                    or fid!=hashlib.sha256(("mac-production:"+pid).encode()).hexdigest()
                    or not isinstance(seller,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",seller)):
                status="manual_review"
            else:
                status=dispatch_commercial_sale_notice(client,seller,fid).get("status")
            if status in ("expired","accepted","not_delivered","uncertain","unchanged","manual_review"):
                row.reference.update({PUSH_STAGE:False,"commercial_push_result":status})
            else:
                status="retry"
        except Exception as exc:
            logger.warning("Commercial push event failed (%s)",type(exc).__name__)
            status="retry"
        counts[status]=counts.get(status,0)+1
    return counts,rows[-1].id if len(rows)==limit else None
