"""Direct Pix orders. No keys, QR images or buyer data in logs."""
import re
import uuid
import logging
from urllib.error import HTTPError

import mp_orders as mp
from mp_orders import require, money, PLANS


STREAM_CENTS = 2500


def validate(data, seller, ref, months, *, streaming=False):
    return validate_amount(data, seller, ref, STREAM_CENTS if streaming else PLANS[months])


def validate_amount(data, seller, ref, expected):
    # Authenticated Orders responses may omit the user and currency on creation.
    oid = data.get("id")
    require(isinstance(oid,str) and re.fullmatch(r"ORD(?!TST)[A-Z0-9]{20,48}",oid)
            and data.get("type") == "online" and data.get("processing_mode") == "automatic"
            and data.get("live_mode", True) is True and data.get("external_reference") == ref
            and str(data.get("user_id",seller)) == seller and data.get("currency","BRL") == "BRL"
            and data.get("country_code","BRA") == "BRA"
            and money(data.get("total_amount")) == expected)
    return oid


def display(data, months, *, streaming=False):
    return display_amount(data, STREAM_CENTS if streaming else PLANS[months])


def display_amount(data, expected):
    if data.get("status") != "action_required" or data.get("status_detail") != "waiting_transfer":
        return {}
    payments = (data.get("transactions") or {}).get("payments") or []
    if not payments:
        return {}
    require(len(payments) == 1)
    p = payments[0]
    method = p.get("payment_method") or {}
    require(p.get("status") == "action_required" and p.get("status_detail") == "waiting_transfer"
            and money(p.get("amount")) == expected and method.get("id") == "pix"
            and method.get("type") == "bank_transfer")
    code = method.get("qr_code")
    if not code:
        return {}
    require(isinstance(code,str) and 30 <= len(code) <= 2048 and code.isprintable()
            and code.startswith("000201") and "br.gov.bcb.pix" in code.lower())
    result = {"pix_code":code}
    image = method.get("qr_code_base64")
    if isinstance(image,str) and re.fullmatch(r"(?:iVBORw0KGgo|/9j/)[a-zA-Z0-9+/]{20,240000}={0,2}",image):
        result["pix_image"] = image
    return result


def create(seller, app, months, email, ref, call):
    payload = mp.draft(app, months, email, ref)
    payload.pop("expiration_time")
    payload["processing_mode"] = "automatic"
    payload["transactions"] = {"payments":[dict(amount=payload["total_amount"],
        payment_method=dict(id="pix",type="bank_transfer"),expiration_time="PT1H")]}
    mp.verify_account(seller,call)
    key = str(uuid.uuid5(uuid.NAMESPACE_URL,"iveplay:mp:pix:"+ref))
    try:
        data = call("/v1/orders",payload,key)
        return validate(data,seller,ref,months), display(data,months)
    except HTTPError as exc:
        logging.warning("Pix order API HTTP %s",exc.code)
        raise mp.Unavailable() from None
    except mp.Unavailable:
        logging.warning("Pix order response failed validation")
        raise

def create_stream(seller, email, ref, call):
    """Separate one-time monthly subscription. Never use a MAC plan."""
    require(isinstance(email, str) and len(email) <= 254 and
            re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email))
    require(re.fullmatch("iveplay-[0-9a-f]{32}",ref))
    amount = "25.00"
    payload = dict(type="online", processing_mode="automatic", payer=dict(email=email),
        external_reference=ref, total_amount=amount,
        items=[dict(title="IVEPLAY - Assinatura de canais de 1 mês", quantity=1, unit_price=amount)],
        transactions=dict(payments=[dict(amount=amount, expiration_time="PT1H",
            payment_method=dict(id="pix",type="bank_transfer"))]))
    mp.verify_account(seller,call)
    key = str(uuid.uuid5(uuid.NAMESPACE_URL,"iveplay:stream:pix:"+ref))
    data = call("/v1/orders",payload,key)
    return validate(data,seller,ref,None,streaming=True), display(data,None,streaming=True)
