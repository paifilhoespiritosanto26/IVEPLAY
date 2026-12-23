"""Read-only Asaas production payment lookup for internal reconciliation.

Not an HTTP route. No payment creation, webhook trust, Firestore writes, or
license activation. Caller must supply an authenticated server-side order.
"""
import json
import os
from decimal import Decimal
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from mac_pix_payment_validation import (
    MacPaymentValidationError, validate_mac_pix_payment,
)


def fetch_verified_production_mac_payment(order, *, timeout=8, opener=urlopen):
    if os.environ.get("ASAAS_ENVIRONMENT") != "production":
        raise MacPaymentValidationError("Production Asaas environment required")
    if not isinstance(order, dict) or order.get("environment") != "production":
        raise MacPaymentValidationError("Production order required")
    # Validate identifier before it is interpolated into a provider URL.
    import re
    pid = order.get("payment_id")
    if not isinstance(pid, str) or re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", pid) is None:
        raise MacPaymentValidationError("Invalid payment identifier")
    if type(timeout) not in (int, float) or not 1 <= timeout <= 15:
        raise MacPaymentValidationError("Invalid timeout")
    key = os.environ.get("ASAAS_API_KEY", "")
    if not key or len(key) < 16:
        raise MacPaymentValidationError("Asaas production credentials unavailable")
    request = Request(
        "https://api.asaas.com/v3/payments/" + pid,
        headers={"access_token": key, "Accept": "application/json"},
        method="GET",
    )
    try:
        with opener(request, timeout=timeout) as response:
            payload = response.read(131073)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise MacPaymentValidationError("Asaas verification unavailable") from exc
    if len(payload) > 131072:
        raise MacPaymentValidationError("Asaas response too large")
    try:
        payment = json.loads(payload.decode("utf-8"), parse_float=Decimal)
    except (UnicodeError, ValueError) as exc:
        raise MacPaymentValidationError("Invalid Asaas response") from exc
    return validate_mac_pix_payment(order, payment, environment="production")
