"""Guarded Asaas commercial PIX transport, not mounted or invoked by hosting.

The POST must only follow a committed exclusive reservation. Never retry a
POST after an uncertain response. Tests must mock the HTTP transport.
"""
import json
import os
import re
import urllib.request
from datetime import date
from decimal import Decimal
from asaas_payment_reconciliation import NoRedirect, ReconciliationError

BASE = "https://api.asaas.com/v3/payments"


def _key(write=False):
    env = os.environ
    name = "IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY" if write else "IVEPLAY_COMMERCIAL_ASAAS_READ_KEY"
    key = env.get(name, "").strip()
    if (env.get("IVEPLAY_COMMERCIAL_MAC_ENABLED") != "yes"
            or env.get("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT") != "production"
            or env.get("IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED") != "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or not key.startswith("$aact_prod_")
            or any(c.isspace() for c in key)
            or (write and env.get("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED") != "yes")):
        raise ReconciliationError("Commercial PIX transport disabled")
    return key


def _payment_id(value):
    if (not isinstance(value, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", value)
            or value.startswith("pay_fixture_")):
        raise ReconciliationError("Invalid payment ID")
    return value


def _request(url, key, *, payload=None, limit=131072):
    headers = {"access_token": key, "User-Agent": "IVEPLAY/1.0", "Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, allow_nan=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers,
                                     method="POST" if payload is not None else "GET")
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=10) as response:
            raw = response.read(limit+1)
            if response.status not in ((200,201) if data is not None else (200,)) or len(raw)>limit:
                raise ValueError("Invalid response")
            result = json.loads(raw, parse_float=Decimal)
        if not isinstance(result,dict):
            raise ValueError("Invalid response")
    except (OSError,ValueError,TypeError,RecursionError):
        raise ReconciliationError("Commercial PIX requires reconciliation") from None
    return result


def create_reserved_pix(payload):
    """Internal transport only; caller owns exclusive transaction reservation."""
    key = _key(write=True)
    expected = {"customer","billingType","value","dueDate","externalReference","description"}
    if (not isinstance(payload,dict) or set(payload)!=expected
            or not isinstance(payload["customer"],str)
            or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",payload["customer"])
            or payload["customer"].startswith("cus_fixture_")
            or payload["billingType"]!="PIX"
            or type(payload["value"]) is not int or payload["value"] not in (5,10,20)
            or not isinstance(payload["externalReference"],str)
            or not re.fullmatch(r"iveplay-mac-[a-f0-9]{64}",payload["externalReference"])
            or payload["description"]!="IVEPLAY - licença de aplicativo"
            or not isinstance(payload["dueDate"],str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",payload["dueDate"])):
        raise ReconciliationError("Invalid reserved PIX payload")
    try:
        date.fromisoformat(payload["dueDate"])
    except ValueError:
        raise ReconciliationError("Invalid due date") from None
    result = _request(BASE,key,payload=payload)
    return _payment_id(result.get("id"))


def retrieve_pix_qr(payment_id):
    """Raw provider response, not for exposure before order verification."""
    key = _key()
    payment_id = _payment_id(payment_id)
    return _request(BASE+"/"+payment_id+"/pixQrCode",key,limit=524288)
