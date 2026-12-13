"""Read-only sandbox payment reconciliation; does not grant access or credit wallets."""
import json
import os
import re
import urllib.request
import urllib.error
from decimal import Decimal, InvalidOperation

class ReconciliationError(RuntimeError):
    pass

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def retrieve_payment(payment_id):
    if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id):
        raise ValueError("Invalid payment identifier")
    key = os.environ.get("ASAAS_API_KEY", "").strip()
    if os.environ.get("ASAAS_ENVIRONMENT") != "sandbox" or not key.startswith("$aact_hmlg_"):
        raise ReconciliationError("Sandbox configuration required")
    req = urllib.request.Request(
        "https://api-sandbox.asaas.com/v3/payments/" + payment_id,
        headers={"access_token": key, "User-Agent": "IVEPLAY/1.0", "Accept": "application/json"},
        method="GET")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            raw = response.read(131073)
            if response.status != 200 or len(raw) > 131072:
                raise ReconciliationError("Unexpected provider response")
            data = json.loads(raw, parse_float=Decimal)
    except (OSError, ValueError, TypeError) as exc:
        raise ReconciliationError("Payment lookup failed") from None
    if not isinstance(data, dict) or data.get("id") != payment_id:
        raise ReconciliationError("Payment identity mismatch")
    return data

def verify_received(payment_id, *, expected_reference, expected_customer, expected_cents, expected_billing_type=None):
    """Expected values must originate from an immutable server-side order, never a webhook."""
    if not isinstance(expected_reference, str) or not expected_reference or not isinstance(expected_customer, str) or not expected_customer.startswith("cus_") or type(expected_cents) is not int or expected_cents <= 0:
        raise ValueError("Invalid expected order")
    if expected_billing_type is not None and expected_billing_type not in ("PIX", "BOLETO", "CREDIT_CARD"):
        raise ValueError("Invalid expected billing type")
    data = retrieve_payment(payment_id)
    try:
        value = data.get("value")
        if type(value) not in (int, Decimal):
            raise ValueError("Invalid amount")
        cents = Decimal(value) * 100
        if not cents.is_finite() or cents != cents.to_integral_value():
            raise ValueError("Invalid amount")
    except (InvalidOperation, TypeError, ValueError):
        raise ReconciliationError("Invalid provider amount") from None
    return (data.get("status") == "RECEIVED"
            and data.get("deleted") is False
            and data.get("externalReference") == expected_reference
            and data.get("customer") == expected_customer
            and (expected_billing_type is None or data.get("billingType") == expected_billing_type)
            and cents == expected_cents)


def retrieve_production_mac_payment(payment_id):
    return _retrieve_production_mac_payment(payment_id, commercial=False)


def retrieve_commercial_mac_payment(payment_id):
    """Dedicated opt-in lookup; leave ASAAS_ENVIRONMENT and Sandbox untouched."""
    return _retrieve_production_mac_payment(payment_id, commercial=True)


def _retrieve_production_mac_payment(payment_id, *, commercial):
    """Opt-in read-only production lookup. Never create or settle a charge.

    Independent configuration; does not change the existing Sandbox client.
    Not called by any hosted route until production fulfillment is reviewed.
    """
    if (not isinstance(payment_id, str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id)
            or payment_id.startswith("pay_fixture_")):
        raise ValueError("Invalid production payment identifier")
    key_name = "IVEPLAY_COMMERCIAL_ASAAS_READ_KEY" if commercial else "IVEPLAY_ASAAS_PRODUCTION_READ_KEY"
    flag = "IVEPLAY_COMMERCIAL_MAC_ENABLED" if commercial else "IVEPLAY_ASAAS_PRODUCTION_MAC_READ"
    environment = "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT" if commercial else "ASAAS_ENVIRONMENT"
    key = os.environ.get(key_name, "").strip()
    if (os.environ.get(flag) != "yes"
            or os.environ.get(environment) != "production"
            or os.environ.get("FIRESTORE_EMULATOR_HOST")
            or not key.startswith("$aact_prod_")
            or any(c.isspace() for c in key)):
        raise ReconciliationError("Production MAC lookup disabled")
    req = urllib.request.Request(
        "https://api.asaas.com/v3/payments/" + payment_id,
        headers={"access_token": key, "User-Agent": "IVEPLAY/1.0",
                 "Accept": "application/json"}, method="GET")
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            raw = response.read(131073)
            if response.status != 200 or len(raw) > 131072:
                raise ReconciliationError("Unexpected production provider response")
            data = json.loads(raw, parse_float=Decimal)
    except (OSError, ValueError, TypeError, RecursionError):
        raise ReconciliationError("Production payment lookup failed") from None
    if not isinstance(data, dict) or data.get("id") != payment_id:
        raise ReconciliationError("Production payment identity mismatch")
    return data


def verify_production_mac_order(order):
    """Retrieve the payment independently and validate a trusted stored order.

    No wallet or license writes. The caller must recheck the stored order
    within the fulfillment transaction.
    """
    from mac_license_transition_preflight import validate_mac_provider_payment
    if not isinstance(order, dict) or order.get("environment") != "production":
        raise ReconciliationError("Production order required")
    return validate_mac_provider_payment(
        retrieve_production_mac_payment(order.get("payment_id")), order)
