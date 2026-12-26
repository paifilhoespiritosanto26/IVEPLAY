"""Issue from a founder confirmation or verified automatic reservation."""
import hashlib
import logging
import re
import time
from datetime import datetime
from urllib.parse import urlsplit, parse_qs

from google.cloud import firestore
from drive_founder_access import require_drive_founder
from sigma_fsplay import create_customer, SigmaError, _ident
from streaming_center import orders, valid


def reserve(db, tx, owner, data, choice, now, *, automatic=False):
    key = data.get("id")
    valid(isinstance(key,str) and re.fullmatch("[0-9a-f]{32}", key))
    ref = orders(db, owner).document(key)
    row = ref.get(transaction=tx).to_dict() or {}
    valid(row.get("state")=="pending" and not row.get("sigma_state"))
    trial = choice["kind"]=="trial"
    if automatic:
        valid(row.get("automatic") and row.get("mobile") and row.get("stage") == ("new" if trial else "paid"))
        valid(trial or (row.get("paid") is True and row.get("kind") == "calendar"))
    else:
        valid(not row.get("automatic") or (row.get("stage")=="review" and
              (trial or row.get("paid") is True)))
    valid(row["kind"]==choice["kind"] and row["kind"] in ("trial","monthly","calendar"))
    valid(row["cents"]==(0 if trial else 2500))
    valid(trial or data.get("paid") is True)
    valid(data.get("confirmed") is True)
    target = "|".join([row["app"],row["mac"],"trial" if trial else "subscription"])
    guard = db.collection("stream_desks").document(owner).collection("sigma_claims").document(
        hashlib.sha256(target.encode()).hexdigest())
    claim = guard.get(transaction=tx).to_dict()
    reserved = row.get("automatic") and claim and claim.get("order")==key and claim.get("reserved")
    valid(reserved or not claim or (not trial and 0 < claim.get("expires_at",0) <= now))
    from stream_mobile import before_issue
    target_device = before_issue(db, tx, owner, row, key, now)
    if claim:
        tx.set(guard,dict(order=key,expires_at=0))
    else:
        tx.create(guard,dict(order=key,expires_at=0))
    tx.update(ref,dict(sigma_state="issuing",sigma_started=now, sigma_package=choice["id"],
                       sigma_cost=choice["credits"], paid=not trial))
    return ref,guard,target_device


def delivery(row, choice, now):
    valid(isinstance(row,dict) and row.get("status")=="ACTIVE")
    valid(row.get("server_id")==choice["server_id"] and row.get("package_id")==choice["id"])
    trial = choice["kind"]=="trial"
    valid(row.get("is_trial")==("YES" if trial else "NO") and row.get("connections")==1)
    valid(row.get("package_is_adult") is not True and row.get("is_mag")!="YES")
    ident = _ident(row.get("id"))
    expiry = datetime.fromisoformat(row["expires_at"].replace("Z","+00:00"))
    valid(expiry.tzinfo is not None)
    end = int(expiry.timestamp())
    if choice["kind"]=="calendar":
        valid(28*86400-3900 <= end-now <= 31*86400+3900)
    else:
        valid(abs(end-now-(14400 if trial else 2592000))<=300)
    link = row.get("m3u_url") or row.get("playlist")
    valid(isinstance(link,str) and len(link)<=4096 and not re.search(r"[\s\\]",link))
    url = urlsplit(link)
    valid(url.scheme in ("http","https") and url.hostname and not url.username and not url.password)
    valid(url.path=="/get.php" and not url.fragment)
    query = parse_qs(url.query)
    for name in ("username","password"):
        values = query.get(name,[])
        valid(len(values)==1 and not re.search(r"[\r\n]",values[0]))
        valid(not row.get(name) or row[name]==values[0])
    return ident,end,link


def issue(db, session, owner, data, catalog, offer):
    try:
        matches = [row for row in catalog() if row.get("id")==data.get("package")
                   and row.get("server_id")==data.get("server")]
    except SigmaError:
        return dict(status="catalog")
    valid(len(matches)==1)
    choice = offer(matches[0])
    valid(choice and type(data.get("cost")) in (float,int) and choice["credits"]==data["cost"])

    @firestore.transactional
    def begin(tx):
        now = int(time.time())
        valid(require_drive_founder(db,tx,session,now)==owner)
        return reserve(db,tx,owner,data,choice,now)

    ref,guard,target_device = begin(db.transaction())
    return dispatch(db, ref, guard, target_device, data["id"], matches[0], choice)


def dispatch(db, ref, guard, target_device, key, package, choice):
    """One supplier POST per reservation, with an indeterminate outcome held for review."""
    result = dict(status="review")
    changes = dict(sigma_state="review")
    step = "request"
    try:
        time.sleep(.65)
        customer = create_customer(package,choice["kind"]=="trial")
        step = "response"
        ident,end,link = delivery(customer,choice,int(time.time()))
        if target_device:
            step = "encrypt"
            from stream_mobile import envelope
            sealed = envelope(target_device[1], key, link)
        result = dict(status="issued",url=link,expiry=end)
        changes = dict(sigma_state="issued",sigma_customer=ident,sigma_expiry=end)
    except SigmaError as exc:
        logging.getLogger(__name__).warning("sigma_create step=%s http=%s",step,exc.status or "unknown")
        if exc.status in (401,402,403,422,429) or exc.reason=="cooldown":
            result = dict(status="refused",code=429 if exc.reason=="cooldown" else exc.status)
            changes = dict(sigma_state=None)
    except Exception as exc:
        logging.getLogger(__name__).warning("sigma_create step=%s failure=%s",step,type(exc).__name__)

    @firestore.transactional
    def finish(tx):
        row = ref.get(transaction=tx).to_dict()
        valid(row["sigma_state"]=="issuing")
        if target_device and result["status"] == "issued":
            box = target_device[0]
            valid(box.get(transaction=tx).to_dict()["order"] == key)
            tx.update(box, dict(sealed=sealed))
            changes.update(state="done", expires_at=end, closed_at=int(time.time()))
        if result["status"]=="refused":
            if row.get("automatic"):
                tx.set(guard,dict(order=key,expires_at=0,reserved=True))
            else:
                tx.delete(guard)
        elif result["status"]=="issued":
            tx.update(guard,dict(expires_at=end))
        tx.update(ref,changes)
    finish(db.transaction())
    if target_device and result["status"] == "issued":
        return dict(status="issued", mobile=True, expiry=end)
    return result
