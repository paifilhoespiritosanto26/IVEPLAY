"""Pure MAC payment-to-license eligibility checks.

This module does not grant licenses, contact Asaas, or mutate Firestore.
Only use with a payment independently retrieved from the matching Asaas
environment and an immutable server-created checkout binding.
"""
from decimal import Decimal, InvalidOperation
import re


class MacFulfillmentError(ValueError):
    pass


def validate_mac_payment(payment, binding, device):
    """Fail closed and return the immutable fulfillment identity.

    Caller must independently authenticate the payment's source and enforce
    transactional idempotency before any license or credit mutation.
    """
    if not all(isinstance(row, dict) for row in (payment, binding, device)):
        raise MacFulfillmentError("Invalid records")
    if binding.get("environment") not in ("sandbox", "production"):
        raise MacFulfillmentError("Unknown payment environment")
    if binding.get("billing_type") != "PIX" or binding.get("currency") != "BRL":
        raise MacFulfillmentError("Unexpected payment method")
    if not isinstance(binding.get("payment_id"), str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", binding["payment_id"]):
        raise MacFulfillmentError("Missing payment identity")
    if (not isinstance(binding.get("customer_id"), str)
            or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", binding["customer_id"])
            or not isinstance(binding.get("external_reference"), str)
            or not re.fullmatch(r"iveplay-mac-[a-f0-9]{64}", binding["external_reference"])):
        raise MacFulfillmentError("Invalid payment binding")
    if (not isinstance(binding.get("order_id"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", binding["order_id"])
            or binding["external_reference"] != "iveplay-mac-" + binding["order_id"]):
        raise MacFulfillmentError("Payment order binding mismatch")
    if (payment.get("id") != binding["payment_id"]
            or payment.get("status") != "RECEIVED"
            or payment.get("deleted") is not False
            or payment.get("billingType") != "PIX"
            or payment.get("customer") != binding.get("customer_id")
            or payment.get("externalReference") != binding.get("external_reference")):
        raise MacFulfillmentError("Provider payment mismatch")
    if (not isinstance(binding.get("seller_id"), str) or not binding["seller_id"]
            or not isinstance(binding.get("installation_id"), str)
            or not re.fullmatch(r"[a-f0-9]{32}", binding["installation_id"])
            or device.get("id") != binding["installation_id"]
            or device.get("owner_id") != binding["seller_id"]
            or device.get("key_hash") != binding.get("key_hash")
            or device.get("mac") != binding.get("mac")
            or device.get("app") != binding.get("app")
            or device.get("expires_at") != binding.get("license_expires_at")
            or device.get("blocked") or device.get("retired") or device.get("archived_at")
            or device.get("recovery_pending")
            or device.get("license_kind") == "founder_permanent"):
        raise MacFulfillmentError("Device binding mismatch")
    from firestore_devices import MAC_LICENSE_PLANS
    months = binding.get("plan_months")
    if type(months) is not int or months not in MAC_LICENSE_PLANS:
        raise MacFulfillmentError("Invalid plan")
    days, cents = MAC_LICENSE_PLANS[months]
    if binding.get("duration_days") != days or binding.get("amount_cents") != cents:
        raise MacFulfillmentError("Invalid plan amount")
    try:
        value = payment.get("value")
        if type(value) not in (int, Decimal):
            raise MacFulfillmentError("Invalid provider amount")
        amount = Decimal(value) * 100
        if not amount.is_finite() or amount != cents:
            raise MacFulfillmentError("Provider amount mismatch")
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise MacFulfillmentError("Invalid provider amount") from exc
    return {"payment_id": binding["payment_id"],
            "seller_id": binding["seller_id"],
            "installation_id": binding["installation_id"],
            "plan_months": months, "duration_days": days,
            "amount_cents": cents, "environment": binding["environment"]}
