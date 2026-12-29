"""Read-only provider reconciliation. No creation, renewal or new Pix.

New automatic purchases require the exact provider ID from the create response.

Legacy orders lost the Sigma customer ID on a duration mismatch. The private
operator confirmation is bound to the creation second, final MAC pairs and
provider expiry. It expires after a day. Neither time nor MAC alone suffices.
"""
import hashlib
import logging
import os
import re
import time

from google.cloud import firestore

import mp_finance
import mp_orders
import player_notices
import sigma_fsplay
import sigma_issue
import sigma_panel
import stream_mobile
from stream_inspection import paid_duration_hold
from streaming_center import orders, valid

log = logging.getLogger(__name__)


def created(customer):
    from datetime import datetime
    value = datetime.fromisoformat(customer["created_at"].replace("Z", "+00:00"))
    valid(value.utcoffset() is not None)
    return int(value.timestamp())


def find_customer(row, issued, expiry):
    products = [raw for raw in sigma_panel.catalog() if raw.get("id")==row["sigma_package"]]
    valid(len(products) == 1)
    choice = sigma_panel.offer(products[0])
    valid(choice and choice["kind"] == "calendar" and choice["credits"] == row["sigma_cost"] <= 1)
    valid(row.get("sigma_review_server", choice["server_id"]) == choice["server_id"])
    # Consult only the authenticated seller's own records. No mutations.
    data, _ = sigma_fsplay._send("/customers?page=1&per_page=25")
    rows = data.get("data")
    valid(not data.get("error") and not data.get("errors") and data.get("success") is not False
          and isinstance(rows,list) and 0 < len(rows) <= 25 and all(isinstance(r,dict) for r in rows))
    nearby = [r for r in rows if r.get("package_id") == choice["id"]
              and abs(created(r)-issued) <= 60]
    log.warning("stream_recovery candidates=%d same_second=%s",len(nearby),
                len(nearby)==1 and created(nearby[0])==issued)
    valid(len(nearby) == 1)
    customer = nearby[0]
    valid(created(customer)==issued and not customer.get("deleted_at"))
    ident, end, link = sigma_issue.delivery(customer,choice,issued)
    valid(end == expiry and row.get("sigma_review_id",ident) == ident)
    return ident, end, link


def payment(db, owner, row, info):
    valid(info and info["owner"]==owner and info["created"]==row["created_at"]
          and info["seller"]==os.environ["MP_PRODUCTION_SELLER_ID"])
    evidence = mp_orders.inspect_order(info["oid"],info["seller"],info["reference"],None,
                                       mp_orders.api,pix=True,streaming=True)
    valid(evidence["status"]=="paid")
    proof = mp_finance.resolve(evidence,mp_orders.api,info["seller"],info["reference"],2500,pix=True)
    valid(proof.get("settlement")=="verified")
    receipt = db.collection("stream_pix_receipts").document(proof["provider_payment_id"])
    return receipt, proof


def attach(db, ref, row, info, receipt, proof, issued, access, *, review=None):
    """Close a single paid order and deliver only to its original mailbox."""
    customer, end, link = access
    owner, key = info["owner"], ref.id
    desk = db.collection("stream_desks").document(owner)
    queue = orders(db,owner)
    target = "|".join([row["app"], row["mac"], "subscription"])
    guard = desk.collection("sigma_claims").document(hashlib.sha256(target.encode()).hexdigest())

    @firestore.transactional
    def deliver(tx):
        at = int(time.time())
        valid(0 <= at-issued < 86400 and at < end)
        valid(ref.get(transaction=tx).to_dict()==row)
        job = db.collection("stream_automatic_jobs").document(key)
        if review is not None:
            valid(review.get(transaction=tx).to_dict()==info)
            valid(not job.get(transaction=tx).exists)
        else:
            valid(info.get("lease") and at < info["due"] and job.get(transaction=tx).to_dict()==info)
            valid(not db.collection("stream_order_reviews").document(key).get(transaction=tx).exists)
        saved = receipt.get(transaction=tx).to_dict()
        expected = dict(order=key,oid=info["oid"],reference=info["reference"],
                        seller=info["seller"],cents=2500,**proof)
        valid(saved and all(saved.get(k)==v for k,v in expected.items()))
        valid(guard.get(transaction=tx).to_dict()==dict(order=key,expires_at=0))
        for field in ("sigma_customer", "sigma_review_id"):
            existing = queue.where(filter=firestore.FieldFilter(field,"==",customer)).limit(2)
            valid(all(doc.id==key for doc in existing.stream(transaction=tx)))
        box, public = stream_mobile.before_issue(db,tx,owner,row,key,at)
        valid("sealed" not in box.get(transaction=tx).to_dict())
        sealed = stream_mobile.envelope(public,key,link)
        tx.update(box,dict(sealed=sealed))
        tx.update(guard,dict(expires_at=end))
        tx.update(ref,dict(state="done",stage="delivered",closed_at=at,expires_at=end,
                   sigma_state="issued",sigma_customer=customer,sigma_expiry=end,
                   sigma_error=None,sigma_step=None,review_recovered_at=at))
        if review is None:
            tx.delete(job)
        else:
            tx.update(review,dict(resolved_at=at,reason="confirmed_calendar_expiry"))
        player_notices.record(db,tx,owner,"stream_month_ready",key,at,row,end)
        return box, sealed

    return deliver(db.transaction())


def refresh_paid(db, ref, row, item):
    """A bounded read after a successful POST. Never match by device or timestamp alone."""
    owner = item["owner"]
    valid(ref.parent.parent.id==owner and row.get("automatic") is True and row.get("mobile") is True
          and row.get("kind")=="calendar" and row.get("cents")==2500 and row.get("paid") is True
          and row.get("state")=="pending" and row.get("stage")=="paid"
          and row.get("sigma_state")=="review" and row.get("sigma_http") in (200,201)
          and row.get("sigma_step") in ("response","encrypt")
          and row.get("sigma_review_server")==item["server"] and row.get("sigma_package")==item["package"]
          and row.get("sigma_cost")==item["credits"] <= 1
          and not any(k in row for k in ("sigma_customer","sigma_expiry","expires_at","closed_at")))
    now = int(time.time())
    valid(0 <= now-row["sigma_started"] < 3600)
    customer = sigma_fsplay.read_customer(row["sigma_review_id"])
    issued = created(customer)
    valid(row["sigma_started"]-30 <= issued <= min(now+30,row["sigma_started"]+120))
    choice = dict(kind="calendar",id=item["package"],server_id=item["server"])
    access = sigma_issue.delivery(customer,choice,issued)
    valid(access[0]==row["sigma_review_id"] and access[1]>now)
    receipt, proof = payment(db,owner,row,item)
    attach(db,ref,row,item,receipt,proof,issued,access)
    log.warning("stream_redelivery completed payment=verified device=matched")


def recover(db, confirmation):
    stage = "confirmation"
    try:
        now = int(time.time())
        match = re.fullmatch(r"([0-9]{10})/([A-F0-9]{4})/([0-9]{10})",confirmation)
        valid(match)
        issued, suffix, expiry = int(match[1]), match[2], int(match[3])
        stage = "window"
        valid(0 <= now-issued < 86400 and now < expiry)
        stage = "owner"
        owner = player_notices.root(db)
        valid(owner)
        queue = orders(db, owner)
        stage = "single_order"
        docs = list(queue.where(filter=firestore.FieldFilter("sigma_started",">=",issued-60))
                    .where(filter=firestore.FieldFilter("sigma_started","<=",issued+60)).limit(3).stream())
        if len(docs) != 1:
            candidates = queue.where(filter=firestore.FieldFilter("created_at",">=",now-86400)).limit(80)
            holds = [d.to_dict() for d in candidates.stream() if paid_duration_hold(d.to_dict())]
            log.warning("stream_recovery window_count=%d open_reviews=%d seconds_from_start=%d",
                        len(docs), len(holds), issued-holds[0]["sigma_started"] if len(holds)==1 else 0)
            return False
        snap = docs[0]
        key, row = snap.id, snap.to_dict()
        stage = "order"
        same_device = row.get("mac","").upper().endswith(":"+suffix[:2]+":"+suffix[2:])
        unfilled = not any(k in row for k in ("sigma_customer","sigma_expiry","expires_at","closed_at"))
        log.warning("stream_recovery open=%s device_match=%s unfilled=%s seconds_from_start=%d "
                    "done=%s issued=%s",
                    paid_duration_hold(row), same_device, unfilled, issued-row["sigma_started"],
                    row.get("state")=="done", row.get("sigma_state")=="issued")
        valid(paid_duration_hold(row) and 0 <= issued-row["sigma_started"] <= 12 and same_device and unfilled)
        stage = "payment"
        review = db.collection("stream_order_reviews").document(key)
        info = review.get().to_dict()
        receipt, proof = payment(db, owner, row, info)
        stage = "supplier"
        access = find_customer(row, issued, expiry)
        stage = "delivery"
        box, sealed = attach(db,snap.reference,row,info,receipt,proof,issued,access,review=review)
        stage = "verify"
        saved, msg = snap.reference.get().to_dict(), box.get().to_dict()
        valid(saved["state"]=="done" and saved["sigma_customer"]==access[0] and saved["expires_at"]==access[1]
              and msg["order"]==key and msg["sealed"]==sealed and msg["owner"]==owner)
        log.warning("stream_recovery completed payment=verified device=matched sealed=True")
        return True
    except Exception as exc:
        log.warning("stream_recovery held stage=%s error=%s",stage,type(exc).__name__)
        return False
