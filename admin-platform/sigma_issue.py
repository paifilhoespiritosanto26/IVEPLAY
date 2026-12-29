"""Issue from a founder confirmation or verified automatic reservation."""
import hashlib
import logging
import re
import time
from calendar import monthrange
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, parse_qs

from google.cloud import firestore
from drive_founder_access import require_drive_founder
from sigma_fsplay import create_customer, customer_data, SigmaError, _ident
from streaming_center import orders, valid


def reserve(db, tx, owner, data, choice, now, *, automatic=False):
    key = data.get("id")
    valid(isinstance(key,str) and re.fullmatch("[0-9a-f]{32}", key))
    ref = orders(db, owner).document(key)
    row = ref.get(transaction=tx).to_dict() or {}
    valid(row.get("state")=="pending" and not row.get("sigma_state"))
    trial = choice["kind"]=="trial"
    if trial and row.get("mobile"):
        valid(row.get("trial_hours",4) == choice.get("trial_hours",4))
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
                       sigma_cost=choice["credits"], paid=not trial,
                       sigma_step=None, sigma_error=None, sigma_http=None))
    return ref,guard,target_device


class DeliveryError(ValueError):
    """Only internal validation codes. Raw values must not reach the order."""
    def __init__(self, code):
        allowed = ("customer", "status", "package", "plan", "connections", "restriction",
                   "identity", "expiry", "duration", "playlist", "url", "credentials")
        self.code = code if code in allowed else "unexpected"
        super().__init__(self.code)


def _flag(value):
    return value.strip().upper() if isinstance(value, str) else None


def calendar_expiry(start, end):
    # Some one-month packages include the complete last day in Brazil.
    # Only accept that specific cut-off in addition to legacy monthly terms.
    if 28*86400-3900 <= end-start <= 31*86400+3900:
        return True
    local = datetime.fromtimestamp(start, ZoneInfo("America/Sao_Paulo"))
    year, month = local.year + (local.month == 12), local.month % 12 + 1
    day = min(local.day, monthrange(year, month)[1])
    cutoff = local.replace(year=year, month=month, day=day, hour=23, minute=59, second=59)
    return end == int(cutoff.timestamp())


def delivery(row, choice, now):
    try:
        row = customer_data(row)
    except ValueError:
        raise DeliveryError("customer") from None
    if _flag(row.get("status")) != "ACTIVE":
        raise DeliveryError("status")
    if row.get("server_id") != choice["server_id"] or row.get("package_id") != choice["id"]:
        raise DeliveryError("package")
    trial = choice["kind"]=="trial"
    if _flag(row.get("is_trial")) != ("YES" if trial else "NO"):
        raise DeliveryError("plan")
    if type(row.get("connections")) not in (int, str) or row["connections"] not in (1,"1"):
        raise DeliveryError("connections")
    for key in ("package_is_adult","is_mag"):
        value = row.get(key)
        if value is not None and value is not False and _flag(value) != "NO":
            raise DeliveryError("restriction")
    try:
        ident = _ident(row.get("id"))
    except ValueError:
        raise DeliveryError("identity") from None
    try:
        stamp = row.get("expires_at")
        if not isinstance(stamp, str) or len(stamp) > 64:
            raise ValueError()
        expiry = datetime.fromisoformat(stamp.strip().replace("Z","+00:00"))
        if expiry.utcoffset() is None:
            raise ValueError()
        end = int(expiry.timestamp())
    except (ValueError, OverflowError, OSError):
        raise DeliveryError("expiry") from None
    if choice["kind"]=="calendar":
        duration_ok = calendar_expiry(now, end)
    else:
        hours = choice.get("trial_hours",4)
        duration_ok = hours in (3,4) and abs(end-now-(hours*3600 if trial else 2592000)) <= 300
    if not duration_ok:
        raise DeliveryError("duration")
    link = row.get("m3u_url") or row.get("playlist")
    if not isinstance(link,str) or len(link)>4096 or re.search(r"[\s\\\x00-\x1f\x7f]",link):
        raise DeliveryError("playlist")
    try:
        url = urlsplit(link)
        if (url.scheme not in ("http","https") or not url.hostname or url.username is not None
                or url.password is not None or url.port == 0 or url.path!="/get.php" or url.fragment):
            raise ValueError()
        query = parse_qs(url.query, keep_blank_values=True, errors="strict")
    except ValueError:
        raise DeliveryError("url") from None
    for name in ("username","password"):
        values = query.get(name,[])
        if (len(values)!=1 or not values[0] or re.search(r"[\x00-\x1f\x7f]",values[0])
                or row.get(name) is not None and row[name] != values[0]):
            raise DeliveryError("credentials")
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
    failure = http = customer = None
    try:
        time.sleep(.65)
        customer = create_customer(package,choice["kind"]=="trial")
        step = "response"
        http = getattr(customer, "http_status", None)
        ident,end,link = delivery(customer,choice,int(time.time()))
        if target_device:
            step = "encrypt"
            from stream_mobile import envelope
            sealed = envelope(target_device[1], key, link)
        result = dict(status="issued",url=link,expiry=end)
        changes = dict(sigma_state="issued",sigma_customer=ident,sigma_expiry=end)
    except SigmaError as exc:
        http = exc.status
        failure = "transport" if http is None else "provider"
        if http in (200,201):
            step = "response"
            failure = "customer" if exc.reason=="invalid customer" else "format"
        if step == "request" and http in (400, 422) and exc.field:
            failure = exc.field if exc.field.startswith("hint_") else "validation_" + exc.field
        if step=="request" and (http in (401,402,403,422,429) or exc.reason=="cooldown"):
            if exc.reason=="cooldown":
                http, failure = 429, "cooldown"
            result = dict(status="refused",code=http)
            changes = dict(sigma_state=None)
    except DeliveryError as exc:
        failure = exc.code
    except Exception:
        failure = "unexpected"
    if failure:
        if type(http) is not int or not 100 <= http <= 599:
            http = None
        # A known customer may take a moment to become active or expose the
        # link. Save only the authenticated reference. Never infer it by time.
        if (target_device and choice["kind"]=="calendar" and http in (200,201)
                and isinstance(customer,dict) and customer.get("package_id")==choice["id"]
                and customer.get("server_id")==choice["server_id"] and _flag(customer.get("is_trial"))=="NO"
                and (failure in ("expiry","duration","playlist","status") or step=="encrypt")):
            try:
                reference = _ident(customer.get("id"))
            except ValueError:
                pass
            else:
                changes.update(sigma_review_id=reference, sigma_review_server=choice["server_id"])
        changes.update(sigma_step=step, sigma_error=failure, sigma_http=http)
        logging.getLogger(__name__).warning("sigma_create step=%s http=%s failure=%s",
                                          step,http or "unknown",failure)

    @firestore.transactional
    def finish(tx):
        row = ref.get(transaction=tx).to_dict()
        valid(row["sigma_state"]=="issuing")
        # Only an explicit structured rejection of the selected package can
        # switch a new zero-credit order. Never infer this from message text.
        if (target_device and row.get("automatic") is True and row.get("mobile") is True
                and row.get("state") == "pending" and row.get("stage") == "new"
                and row.get("kind") == "trial" and row.get("paid") is False
                and row.get("cents") == row.get("sigma_cost") == 0
                and step == "request" and http in (400, 422) and failure == "validation_package_id"
                and row.get("sigma_package") == choice["id"]
                and not any(k in row for k in ("previous_trial_package", "trial_retry_at",
                                              "sigma_customer", "sigma_expiry", "expires_at"))):
            msg = target_device[0].get(transaction=tx).to_dict() or {}
            claim = guard.get(transaction=tx).to_dict()
            valid(msg.get("order") == key and "sealed" not in msg
                  and claim == dict(order=key, expires_at=0))
            tx.set(guard, dict(order=key, expires_at=0, reserved=True))
            tx.update(ref, dict(sigma_state=None, previous_trial_package=choice["id"],
                                previous_trial_started=row["sigma_started"], previous_trial_http=http,
                                trial_retry_at=int(time.time()), sigma_error=failure, sigma_step=step,
                                sigma_http=http))
            return True
        if target_device and result["status"] == "issued":
            box = target_device[0]
            valid(box.get(transaction=tx).to_dict()["order"] == key)
            tx.update(box, dict(sealed=sealed))
            if row.get("automatic") and row.get("mobile"):
                from player_notices import record
                kind = "stream_trial_ready" if row["kind"] == "trial" else "stream_month_ready"
                record(db,tx,ref.parent.parent.id,kind,key,int(time.time()),row,end)
            changes.update(state="done", expires_at=end, closed_at=int(time.time()))
        if result["status"]=="refused":
            if row.get("automatic"):
                tx.set(guard,dict(order=key,expires_at=0,reserved=True))
            else:
                tx.delete(guard)
        elif result["status"]=="issued":
            tx.update(guard,dict(expires_at=end))
        tx.update(ref,changes)
    if finish(db.transaction()):
        return dict(status="alternate_trial")
    if target_device and result["status"] == "issued":
        return dict(status="issued", mobile=True, expiry=end)
    return result
