"""Read-only Mercado Pago financial evidence. No transfer or wallet credit."""
from contextlib import closing
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from mp_orders import money, require, PLANS


def financials(payment, provider_id, seller, reference, gross):
    require(str(payment.get("id")) == provider_id and payment.get("live_mode") is True
            and str(payment.get("collector_id")) == seller
            and payment.get("external_reference") == reference
            and payment.get("currency_id") == "BRL"
            and payment.get("status") == "approved" and payment.get("status_detail") == "accredited"
            and money(payment.get("transaction_amount")) == gross
            and money(payment.get("transaction_amount_refunded")) == 0
            and not payment.get("refunds") and not payment.get("chargebacks"))
    net = money(payment["transaction_details"]["net_received_amount"])
    require(0 <= net <= gross)
    return dict(settlement="verified", net_cents=net, deductions_cents=gross-net,
                provider_payment_id=provider_id)


def resolve(evidence, call, seller, reference, gross, *, pix=False):
    payment_id = evidence.get("provider_payment_id")
    # Orders may return an alphanumeric Pix reference instead of a Payments ID.
    # Search only locates a candidate. Verify it independently via Payments.
    if pix and isinstance(payment_id, str) and not payment_id.isdecimal():
        require(re.fullmatch("iveplay-[0-9a-f]{32}", reference))
        page = call("/v1/payments/search?external_reference="+reference+"&limit=2")
        rows = page.get("results")
        require(page.get("paging", {}).get("total") == 1 and isinstance(rows, list)
                and len(rows) == 1 and rows[0].get("external_reference") == reference)
        payment_id = str(rows[0].get("id"))
    if not isinstance(payment_id, str) or not re.fullmatch("[1-9][0-9]{0,23}", payment_id):
        return {"settlement":"pending_reconciliation"}
    try:
        payment = call("/v1/payments/"+payment_id)
        if pix:
            require(payment.get("payment_method_id") == "pix")
    except (OSError, TimeoutError, ValueError):
        return {"settlement":"pending_reconciliation"}
    try:
        return financials(payment, payment_id, seller, reference, gross)
    except (ValueError, TypeError, AttributeError, KeyError):
        return {"settlement":"review"}


def summary(rows, seller):
    zone = ZoneInfo("America/Sao_Paulo")
    today = datetime.now(zone).date()
    days = {(today-timedelta(days=n)).isoformat():dict(count=0,revenue_cents=0,margin_cents=0)
            for n in range(6,-1,-1)}
    seen = set()
    gross = total_net = deductions = pending = review = 0
    for key, row in rows:
        require(len(seen) < 5000 and key not in seen and row.get("payment_id") == key
                and row.get("seller_id") == seller and row.get("provider") == "mercadopago"
                and row.get("environment") == "production" and row.get("currency") == "BRL"
                and type(row.get("plan_months")) is int and row["plan_months"] in PLANS
                and type(row.get("gross_cents")) is int and row["gross_cents"] == PLANS[row["plan_months"]])
        seen.add(key)
        amount = row["gross_cents"]
        gross += amount
        require(type(row.get("verified_at")) is int and row["verified_at"] > 0)
        day = days.get(datetime.fromtimestamp(row["verified_at"],zone).date().isoformat())
        if day is not None:
            day["count"] += 1
            day["revenue_cents"] += amount
        if row.get("settlement") == "review":
            review += 1
        elif row.get("settlement") == "pending_reconciliation":
            pending += 1
        else:
            require(row.get("settlement") == "verified")
            net, adjustment = row["net_cents"], row["deductions_cents"]
            require(type(net) is int and type(adjustment) is int and net >= 0 and adjustment >= 0
                    and net + adjustment == amount)
            if day is not None:
                day["margin_cents"] += net
            total_net += net
            deductions += adjustment
    return dict(provider="mercadopago", activations=len(seen), gross=gross, net=total_net,
                deductions=deductions, pending=pending, review=review,
                activation_days=[dict(date=k,**v) for k,v in days.items()])


def report(seller):
    from commercial_resellers import owner_valid
    from mac_commercial_client import create_commercial_client
    with closing(create_commercial_client()) as db:
        from commercial_resellers import roots
        require(all(roots()) and owner_valid(db,seller))
        query = db.collection("mp_mac_receipts").where("seller_id","==",seller).limit(5001)
        rows=[(d.id,d.to_dict()) for d in query.stream(timeout=5,retry=None)]
        result=summary(rows,seller)
        result["receipts"]=[dict(time=r["verified_at"],gross=r["gross_cents"],months=r["plan_months"],
                                 state=r["settlement"]) for _,r in
                            sorted(rows,key=lambda item:item[1]["verified_at"],reverse=True)[:20]]
        if seller!=roots()[1]:
            import time
            credits=db.collection("credit_wallets").document(seller).get(timeout=3,retry=None).to_dict() or {}
            actor=db.collection("accounts").document(seller).get(timeout=3,retry=None).to_dict() or {}
            require(credits.get("account_id")==seller and type(credits.get("balance")) is int)
            result["commercial_credits"]=dict(balance=credits["balance"],reserved=credits.get("mp_reserved",0),
                unlimited=actor.get("role")=="chef_master" or (credits.get("unlimited_until") or 0)>time.time())
        return result
