"""Founder catalog only. Device-initiated trials and independently verified Pix orders."""
import hashlib
import logging
import os
import secrets
import threading
import time
from contextlib import nullcontext

from google.cloud import firestore
import mp_activation
import mp_finance
import mp_orders
import mp_pix
import sigma_panel
import sigma_issue
from streaming_center import orders, valid
from sigma_fsplay import trial_hours

log = logging.getLogger(__name__)
QUEUE = "stream_automatic_jobs"


def enabled(trial):
    return bool(os.environ.get("SIGMA_API_TOKEN")) and (trial or mp_activation.enabled(os.environ))


def now():
    return int(time.time())


def queue(db, tx, key, owner, data, guard, start):
    trial = data["kind"] == "trial"
    valid(enabled(trial))
    item = dict(owner=owner, guard=guard.id, due=start, created=start, attempts=0)
    if not trial:
        item.update(seller=os.environ["MP_PRODUCTION_SELLER_ID"], reference="iveplay-"+secrets.token_hex(16),
                    payer=hashlib.sha256((key+data["email"]).encode()).hexdigest())
    tx.create(db.collection(QUEUE).document(key), item)
    tx.set(guard, dict(order=key, expires_at=0, reserved=True))


def select(trial, target=None, *, refused_package=None, quoted_hours=None):
    """Only use a current non-adult one-connection offer at the agreed price ceiling."""
    options = []
    for raw in sigma_panel.catalog():
        choice = sigma_panel.offer(raw)
        if not choice or choice["kind"] != ("trial" if trial else "calendar"):
            continue
        if choice["credits"] > (0 if trial else 1):
            continue
        if trial and choice["trial_hours"] != (trial_hours() if quoted_hours is None else quoted_hours):
            continue
        if trial and refused_package is not None and choice["id"] == refused_package:
            continue
        if target and (choice["id"], choice["server_id"], choice["credits"]) != (
                target["package"], target["server"], target["credits"]):
            continue
        options.append((choice, raw))
    if not options:
        return None
    choice, raw = min(options, key=lambda option: (option[0]["credits"], option[0]["server_id"], option[0]["id"]))
    if not trial:
        balance = sigma_panel.snapshot()
        if balance.get("status") != "connected" or balance.get("credits", -1) < choice["credits"]:
            return None
    return choice, raw


_active = set()
_active_lock = threading.Lock()


def advance(db, key, email=None):
    # Avoid competing local transactions from the scheduler, the TV and a phone.
    # The database lease remains authoritative across server instances.
    identity = (db.project, key)
    with _active_lock:
        if identity in _active:
            return
        _active.add(identity)
    try:
        _advance(db,key,email)
    finally:
        with _active_lock:
            _active.discard(identity)


def _advance(db, key, email):
    """Take a short lease. A lost response to a Sigma POST can never trigger a retry."""
    job = db.collection(QUEUE).document(key)
    lease = secrets.token_hex(16)

    @firestore.transactional
    def acquire(tx):
        item = job.get(transaction=tx).to_dict()
        if not item or (item["due"] > now() and not (email and not item.get("lease") and not item.get("oid"))):
            return None
        ref = orders(db, item["owner"]).document(key)
        row = ref.get(transaction=tx).to_dict() or {}
        if row.get("state") != "pending" or not row.get("automatic") or not row.get("mobile"):
            tx.delete(job)
            return None
        if row["stage"] in ("new", "resume") and row["kind"] == "calendar" and email is not None:
            valid(hashlib.sha256((key+email).encode()).hexdigest() == item["payer"])
        item.update(lease=lease, due=now()+120)
        tx.update(job, dict(lease=lease,due=item["due"]))
        return item, ref, row

    try:
        result = acquire(db.transaction())
    except ValueError as exc:
        from google.api_core.exceptions import Aborted
        if isinstance(exc.__cause__, Aborted):
            return
        raise
    if not result:
        return
    item, ref, row = result
    owner, stage = item["owner"], row["stage"]
    guard = db.collection("stream_desks").document(owner).collection("sigma_claims").document(item["guard"])
    trial = row["kind"] == "trial"

    def ownership(tx):
        current = job.get(transaction=tx).to_dict() or {}
        valid(current.get("lease") == lease)
        return current

    def update(next_stage, delay=0, **fields):
        @firestore.transactional
        def apply(tx):
            current = ownership(tx)
            order = ref.get(transaction=tx).to_dict() or {}
            if order.get("state") != "pending":
                tx.delete(job)
                return
            valid(order["stage"] == stage)
            if next_stage == "cancelled":
                claim = guard.get(transaction=tx).to_dict() or {}
                valid(claim.get("order")==key and claim.get("reserved") and not order.get("paid"))
                tx.delete(guard)
                tx.update(ref,dict(state="cancelled",stage="cancelled",closed_at=now()))
                tx.delete(job)
            elif next_stage == "review":
                tx.update(ref,dict(stage="review"))
                # Retain payment identifiers for reconciliation, never the QR or payer.
                tx.set(db.collection("stream_order_reviews").document(key),
                       {k:current[k] for k in ("owner","oid","seller","reference","created") if k in current})
                tx.delete(job)
                from player_notices import record
                record(db,tx,owner,"stream_review",key,now(),order)
            else:
                valid(next_stage in ("pix","resume","paid","new"))
                tx.update(ref,dict(stage=next_stage))
                if "oid" in fields and not current.get("oid"):
                    tx.create(db.collection("stream_pix_index").document(fields["oid"]),
                              dict(key=key,seller=current["seller"]))
                current.update(fields)
                current.update(due=now()+delay,lease=None)
                tx.set(job,current)
        apply(db.transaction())

    try:
        age = now()-item["created"]
        if not trial and stage=="paid" and row.get("sigma_review_id"):
            # A confirmed creation can only be checked by GET. This branch
            # precedes all package selection and reservation, also after restart.
            if not enabled(False):
                return update("review")
            from stream_recovery import refresh_paid
            try:
                refresh_paid(db,ref,row,item)
            except Exception as exc:
                attempt = item.get("read_attempts",0)+1
                log.warning("stream_redelivery check=%d failure=%s",attempt,type(exc).__name__)
                if attempt >= 3:
                    return update("review")
                return update("paid",15*attempt,read_attempts=attempt)
            return
        if row.get("sigma_state") in ("issuing","review"):
            return update("review")
        if stage in ("new", "resume") and not trial:
            if age >= 3600:
                return update("review" if stage == "resume" else "cancelled")
            if not email:
                return update("resume", 0 if stage=="new" else 120)
            if item["attempts"]>=3:
                return update("review")
            valid(enabled(False) and item["seller"]==os.environ["MP_PRODUCTION_SELLER_ID"])
            selected = select(False, item if item.get("initiated") else None)
            if not selected:
                return update("cancelled" if stage=="new" else "review")
            choice, _ = selected
            # Keep only a digest of the payer. An interrupted creation can resume
            # with the same reference, idempotency key and e-mail.
            arrival = item.get("initiated") or now()

            @firestore.transactional
            def mark_started(tx):
                ownership(tx)
                valid(ref.get(transaction=tx).to_dict()["stage"] == stage)
                tx.update(ref,dict(stage="resume"))
                tx.update(job,dict(initiated=arrival,package=choice["id"],
                                   server=choice["server_id"],credits=choice["credits"]))

            mark_started(db.transaction())
            stage = "resume"
            try:
                oid, shown = mp_pix.create_stream(item["seller"],email,item["reference"],mp_orders.api)
            except Exception:
                return update("resume", 3, attempts=item["attempts"]+1)
            return update("pix", 8, oid=oid, initiated=arrival,
                          code=shown.get("pix_code",""), package=choice["id"],
                          server=choice["server_id"], credits=choice["credits"])
        if stage == "pix":
            seller = item["seller"]
            valid(enabled(False) and seller==os.environ["MP_PRODUCTION_SELLER_ID"])
            evidence = mp_orders.inspect_order(item["oid"],seller,item["reference"],None,
                                               mp_orders.api,pix=True,streaming=True)
            if evidence["status"] == "closed":
                return update("cancelled")
            if evidence["status"] == "pending":
                if age > 7200:
                    return update("review")
                return update("pix", 10 if age < 300 else 45, attempts=0,
                              code=evidence.get("pix_code") or item["code"])
            if evidence["status"] != "paid":
                return update("review")
            proof = mp_finance.resolve(evidence,mp_orders.api,seller,item["reference"],2500,pix=True)
            if proof.get("settlement") == "pending_reconciliation" and age < 7200:
                return update("pix", 15, code="")
            if proof.get("settlement") != "verified":
                return update("review")
            receipt = db.collection("stream_pix_receipts").document(proof["provider_payment_id"])

            @firestore.transactional
            def settle(tx):
                current = ownership(tx)
                order = ref.get(transaction=tx).to_dict()
                valid(order["state"]=="pending" and order["stage"]=="pix" and order["cents"]==2500
                      and order["kind"]=="calendar" and current["oid"]==item["oid"])
                valid(not receipt.get(transaction=tx).exists)
                tx.create(receipt,dict(order=key,oid=item["oid"],reference=item["reference"],
                          seller=seller,cents=2500,verified_at=now(),**proof))
                tx.update(ref,dict(paid=True,stage="paid"))
                # Same commit as the unique verified receipt. No push inside retries.
                from player_notices import record
                record(db,tx,owner,"stream_paid",key,now(),dict(order,paid=True))
                tx.update(job,dict(code="",stage_paid_at=now(),attempts=0))
            settle(db.transaction())
            stage = "paid"

        valid((trial and stage=="new") or (not trial and stage=="paid"))
        if trial and age > 300:
            return update("cancelled")
        previous = row.get("previous_trial_package") if trial else None
        selected = select(trial, None if trial else item, refused_package=previous,
                          quoted_hours=row.get("trial_hours",4))
        if not selected:
            if previous:
                return update("review")
            return update("cancelled" if trial else "review")
        choice, raw = selected

        @firestore.transactional
        def begin(tx):
            ownership(tx)
            return sigma_issue.reserve(db,tx,owner,dict(id=key,confirmed=True,paid=not trial),
                                       choice,now(),automatic=True)

        reservation = begin(db.transaction())
        response = sigma_issue.dispatch(db,*reservation,key,raw,choice)
        if response.get("status")=="issued" and response.get("mobile") is True:
            job.delete()
        elif not trial and response.get("status")=="review" and ref.get().to_dict().get("sigma_review_id"):
            update("paid",5,read_attempts=0)
        elif response.get("status") == "alternate_trial" and trial and not previous:
            update("new", 0)
        elif response.get("status")=="refused" and response.get("code")==429 and item["attempts"] < 3:
            update(stage, 60, attempts=item["attempts"]+1)
        else:
            update("review")
    except Exception as exc:
        # No provider messages, payer or device details in diagnostics.
        log.warning("stream_processing stage=%s failure=%s",stage,type(exc).__name__)
        tries = item["attempts"]+1
        update("review" if tries>=8 else stage,min(120,10*tries),attempts=tries)


def respond(db, owner, key, email):
    advance(db,key,email)
    ref=orders(db,owner).document(key)
    row=ref.get().to_dict()
    if row["state"]=="done":
        return dict(status="preparing")  # caller repeats the authenticated read
    if row["state"]=="cancelled":
        return dict(status="unavailable" if email or row["kind"]=="trial" else "cancelled")
    if row["stage"]=="review":
        return dict(status="review")
    if row["stage"]=="paid":
        return dict(status="paid")
    item=db.collection(QUEUE).document(key).get().to_dict() or {}
    if row["stage"]=="resume":
        return dict(status="preparing" if item.get("lease") else "resume")
    if row["stage"]=="pix" and item.get("code") and now()-item["initiated"] < 3590:
        return dict(status="pix",pix_code=item["code"])
    return dict(status="preparing")


def wake(db, oid, seller):
    """A signed Order event can only request a fresh independent check."""
    @firestore.transactional
    def notify(tx):
        index = db.collection("stream_pix_index").document(oid).get(transaction=tx).to_dict()
        if not index or index.get("seller")!=seller:
            return False
        ref = db.collection(QUEUE).document(index["key"])
        row = ref.get(transaction=tx).to_dict()
        if row and row.get("oid")==oid and not row.get("lease"):
            tx.update(ref,dict(due=now()))
        return True
    return notify(db.transaction())


def _process_due(db, app=None):
    pending = db.collection(QUEUE).where(filter=firestore.FieldFilter("due","<=",now())).limit(12)
    for doc in list(pending.stream()):
        # Rechecking commercial access needs the panel's process-local mounts.
        with app.app_context() if app is not None else nullcontext():
            advance(db, doc.id)


def defer_start(db, app):
    """Never start supplier I/O or the order queue in a preloading master.

    A child could inherit a locked provider connection gate without its owning
    thread. Only the serving process has the commercial license mounts.
    """
    if (os.getenv("FIRESTORE_EMULATOR_HOST") or not os.getenv("SIGMA_API_TOKEN")
            or app.extensions.get("stream_deferred")):
        return False
    app.extensions["stream_deferred"] = True
    original = app.wsgi_app
    lock = threading.Lock()
    started = None

    def dispatch(environ, start_response):
        nonlocal started
        pid = os.getpid()
        if started != pid:
            with lock:
                if started != pid:
                    try:
                        start(db, app)
                    except Exception as exc:
                        log.warning("stream_scheduler unavailable=%s", type(exc).__name__)
                    else:
                        started = pid
                        try:
                            sigma_panel.start_probe()
                        except Exception as exc:
                            log.warning("sigma_probe unavailable=%s", type(exc).__name__)
        return original(environ, start_response)

    app.wsgi_app = dispatch
    return True


def start(db, app=None):
    if os.getenv("FIRESTORE_EMULATOR_HOST") or not os.getenv("SIGMA_API_TOKEN"):
        return
    log.warning("stream_automatic trial=%s pix=%s pid=%s",enabled(True),enabled(False),os.getpid())

    def run():
        ready = False
        if app is not None and os.getenv("IVEPLAY_CONFIRMED_STREAM_REVIEW"):
            with app.app_context():
                try:
                    from stream_recovery import recover
                    recover(db, os.environ["IVEPLAY_CONFIRMED_STREAM_REVIEW"])
                except Exception as exc:
                    log.warning("stream_recovery held error=%s", type(exc).__name__)
        while True:
            time.sleep(15)
            try:
                _process_due(db, app)
                if not ready:
                    log.warning("stream_scheduler ready pid=%s", os.getpid())
                    ready = True
            except Exception as exc:
                ready = False
                log.warning("stream_scheduler unavailable=%s",type(exc).__name__)
                time.sleep(30)

    def alerts():
        import player_notices
        try:
            player_notices.diagnostics(db)
        except Exception as exc:
            log.warning("player_settings unavailable=%s",type(exc).__name__)
        while True:
            time.sleep(15)
            try:
                player_notices.drain(db)
            except Exception as exc:
                log.warning("player_push queue_error=%s",type(exc).__name__)

    threading.Thread(target=run,name="stream-orders",daemon=True).start()
    threading.Thread(target=alerts,name="player-notices",daemon=True).start()
