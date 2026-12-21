"""Read-only commercial receipts, statement and pinned founder balance."""
from contextlib import closing
from datetime import date, datetime, timedelta
from decimal import Decimal
import re
import logging
from asaas_payment_reconciliation import ReconciliationError
from time import monotonic
from zoneinfo import ZoneInfo
from founder_sale_inbox import batch, verified_labels
from mac_commercial_pix_transport import _key, _request

ZONE = ZoneInfo("America/Sao_Paulo")
BASE = "https://api.asaas.com/v3/"
MAX_PIX_CENTS = 79


def cents(value):
    if type(value) not in (int, Decimal) or not Decimal(value).is_finite() or abs(value)>1000000000:
        raise ValueError("Invalid amount")
    amount = value * 100
    if int(amount) != amount:
        raise ValueError("Invalid precision")
    return int(amount)


def pix_fee(due_date=None):
    row = _request(BASE+"myAccount/fees/", _key())["payment"]["pix"]
    if row["type"] != "FIXED" or row["percentageFee"] not in (0,None):
        raise ValueError("Unknown fee model")
    fee = cents(row["fixedFeeValue"])
    if row.get("fixedFeeValueWithDiscount") is not None and row.get("discountExpiration"):
        end = datetime.strptime(row["discountExpiration"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZONE)
        if end > datetime.now(ZONE) and (due_date is None or date.fromisoformat(due_date) < end.date()):
            fee = cents(row["fixedFeeValueWithDiscount"])
    if fee < 0:
        raise ValueError("Invalid fee")
    return fee


def check_cost(customer, due_date=None):
    if not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer) or customer.startswith("cus_fixture_"):
        raise ValueError("Invalid customer")
    if pix_fee(due_date) > MAX_PIX_CENTS:
        raise ValueError("PIX fee above limit")
    url = BASE+"customers/"+customer
    key = _key()
    profile = _request(url,key)
    if profile.get("id") != customer or profile.get("deleted") is True:
        raise ValueError("Invalid customer")
    if profile.get("notificationDisabled") is True:
        return
    rules = _request(url+"/notifications",key)
    if rules.get("hasMore") is not False or not rules["data"] or len(rules["data"]) != rules["totalCount"]:
        raise ValueError("Incomplete notifications")
    for row in rules["data"]:
        if row.get("enabled") is False:
            continue
        if (row.get("enabled") is not True or row.get("emailEnabledForCustomer") is not False
                or row.get("smsEnabledForCustomer") is not False
                or row.get("whatsappEnabledForCustomer") is not False
                or any(v is not False and v is not None for k,v in row.items() if "Enabled" in k)):
            raise ValueError("Paid notification risk")


def _finance_read(url, key, deadline, kind):
    # Retry only this read. Never replay a transfer or a charge.
    for attempt in range(2):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise ValueError("Statement deadline reached")
        try:
            return _request(url, key, limit=524288, timeout=min(12, remaining))
        except ReconciliationError as exc:
            cause = exc.__context__
            status = getattr(cause, "code", None)
            transient = status in (404, 408, 502, 503, 504) or (
                status is None and isinstance(cause, (TimeoutError, ConnectionError, OSError)))
            logging.getLogger(__name__).warning(
                "%s read failed: attempt=%d response=%s category=%s format=%s", kind,
                attempt+1, status if type(status) is int else "none", type(cause).__name__,
                "json" if "json" in str((getattr(cause,"headers",None) or {}).get("Content-Type","")).lower() else "other")
            if attempt or not transient:
                raise


def statement(start, end):
    key = _key()
    deadline = monotonic()+24
    offset = 0
    while offset < 5000 and monotonic()<deadline:
        page = _finance_read(BASE+f"financialTransactions?startDate={start}&finishDate={end}&limit=100&offset={offset}&order=asc", key, deadline, "statement")
        rows = page["data"]
        if not isinstance(rows,list) or len(rows)>100:
            raise ValueError("Invalid statement")
        yield from rows
        offset += len(rows)
        if page.get("hasMore") is False:
            if page.get("totalCount",offset)!=offset:
                raise ValueError("Statement changed")
            return
        if not rows or page.get("hasMore") is not True:
            break
    raise ValueError("Incomplete statement")


def verified_sales(db,seller):
    from commercial_resellers import owner_valid
    if not owner_valid(db,seller):
        raise ValueError("Invalid seller")
    sales = {}
    query=db.collection("activation_sales").where("seller_id","==",seller).limit(5001)
    ids=[doc.id for doc in query.stream(timeout=5,retry=None)]
    if len(ids)>5000:
        raise ValueError("Too many sales")
    for i in range(0,len(ids),100):
        group=ids[i:i+100]
        labels=dict(verified_labels(db,seller,group))
        if len(labels)!=len(group):
            raise ValueError("Unverified activation")
        events=batch(db,"credit_events",labels)
        receipts=batch(db,"commercial_mac_receipts",[r["payment_id"] for r in events.values()])
        for fid,app in labels.items():
            event=events[fid]
            pid=event["payment_id"]
            receipt=receipts[pid]
            if (pid in sales or event["seller_id"]!=seller or receipt["seller_id"]!=seller
                    or receipt["wallet_credited"] is not True or receipt["access_granted"] is not True):
                raise ValueError("Invalid receipt")
            sales[pid]=dict(app=app,stamp=event["created_at"],gross=event["amount_cents"],
                            expected_fee=receipt["provider_fee_cents"])
    return sales


def reconcile(sales, entries, today):
    rows={p:dict(app=r["app"],stamp=r["stamp"],gross=0,pix=0,messages=0,other=0) for p,r in sales.items()}
    seen=set()
    for item in entries:
        pid=item.get("paymentId")
        if pid not in rows:
            continue
        key=item["id"]
        if not key or key in seen:
            raise ValueError("Repeated entry")
        seen.add(key)
        row=rows[pid]
        value=cents(item["value"])
        kind=item["type"]
        if kind=="PAYMENT_RECEIVED":
            if row["gross"] or value<=0:
                raise ValueError("Repeated payment")
            row["gross"]=value
        elif kind=="PAYMENT_FEE":
            row["pix"]-=value
        elif kind in ("PAYMENT_MESSAGING_NOTIFICATION_FEE","PAYMENT_SMS_NOTIFICATION_FEE","PHONE_CALL_NOTIFICATION_FEE"):
            row["messages"]-=value
        else:
            row["other"]+=value
    days={(today-timedelta(days=i)).isoformat():dict(count=0,revenue_cents=0,margin_cents=0) for i in range(6,-1,-1)}
    for pid,row in rows.items():
        if row["gross"]!=sales[pid]["gross"] or row["pix"]!=sales[pid]["expected_fee"]:
            raise ValueError("Pending reconciliation")
        row["net"]=row["gross"]-row["pix"]-row["messages"]+row["other"]
        day=datetime.fromtimestamp(row["stamp"],ZONE).date().isoformat()
        if day in days:
            days[day]["count"]+=1
            days[day]["revenue_cents"]+=row["gross"]
            days[day]["margin_cents"]+=row["net"]
    totals={k:sum(r[k] for r in rows.values()) for k in ("gross","pix","messages","net","other")}
    return dict(commercial=True,activations=len(rows),revenue_cents=totals["gross"],totals=totals,
                activation_days=[dict(date=k,**d) for k,d in days.items()],
                entries=sorted(rows.values(),key=lambda r:r["stamp"],reverse=True)[:50])


def receipt_summary(sales, today):
    """Only verified activations. This is not an available bank balance."""
    days={(today-timedelta(days=i)).isoformat():dict(count=0,revenue_cents=0,margin_cents=None)
          for i in range(6,-1,-1)}
    gross=fees=0
    for row in sales.values():
        amount,fee=row["gross"],row["expected_fee"]
        if type(amount) is not int or type(fee) is not int or not 0 <= fee <= amount or amount<=0:
            raise ValueError("Invalid receipt amounts")
        gross+=amount
        fees+=fee
        day=datetime.fromtimestamp(row["stamp"],ZONE).date().isoformat()
        if day in days:
            days[day]["count"]+=1
            days[day]["revenue_cents"]+=amount
    return dict(receipts_only=True,activations=len(sales),gross=gross,pix=fees,
                activation_days=[dict(date=k,**v) for k,v in days.items()])


def founder_balance(seller):
    from commercial_resellers import owner_valid
    from mac_commercial_client import create_commercial_client
    from billing_owner import is_founder_checkout
    with closing(create_commercial_client()) as db:
        lock=db.collection("system").document("super_admin").get(timeout=3,retry=None).to_dict()
        if not owner_valid(db,seller) or not is_founder_checkout(seller,lock):
            raise ValueError("Not founder")
    result=_finance_read(BASE+"finance/balance",_key(),monotonic()+24,"balance")
    return dict(balance_cents=cents(result["balance"]),checked_at=int(datetime.now(ZONE).timestamp()))


def report(seller, *, receipts_only=False):
    from mac_commercial_client import create_commercial_client
    with closing(create_commercial_client()) as db:
        sales=verified_sales(db,seller)
        from commercial_resellers import roots
        credit_info=None
        if seller!=roots()[1]:
            credits=db.collection("credit_wallets").document(seller).get(timeout=3,retry=None).to_dict() or {}
            owner=db.collection("accounts").document(seller).get(timeout=3,retry=None).to_dict() or {}
            if credits.get("account_id")!=seller or type(credits.get("balance")) is not int or credits["balance"]<0:
                raise ValueError("Invalid credit wallet")
            credit_info=dict(balance=credits["balance"],unlimited=owner.get("role")=="chef_master" or
                             (credits.get("unlimited_until") or 0)>int(datetime.now(ZONE).timestamp()))
    today=datetime.now(ZONE).date()
    if receipts_only:
        return receipt_summary(sales,today)
    start=min((datetime.fromtimestamp(r["stamp"],ZONE).date() for r in sales.values()),default=today)
    out=reconcile(sales,statement(start-timedelta(days=1),today) if sales else [],today)
    out["commercial_credits"]=credit_info
    out["limit"]=MAX_PIX_CENTS
    try:
        out["fee"]=pix_fee()
    except Exception:
        out["fee"]=None
    return out
