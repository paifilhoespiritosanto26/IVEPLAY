"""Fail-closed, side-effect-free validation of Asaas PIX payment against a trusted MAC order.

Preparation for issue #15. Does not make provider calls, write Firestore, or grant licenses.
"""
from decimal import Decimal, InvalidOperation
import re


class MacPaymentValidationError(ValueError):
    pass


def validate_mac_pix_payment(order, payment, *, environment):
    """Return a canonical verified receipt or raise; order must come from trusted storage."""
    if environment not in ("sandbox", "production"):
        raise MacPaymentValidationError("Invalid environment")
    if not isinstance(order, dict) or not isinstance(payment, dict):
        raise MacPaymentValidationError("Invalid input")
    expected = {
        "order_id": r"[0-9a-f]{64}",
        "installation_id": r"[0-9a-f]{32}",
        "seller_id": r"[A-Za-z0-9_-]{1,128}",
        "payment_id": r"pay_[A-Za-z0-9_-]{1,100}",
        "customer_id": r"cus_[A-Za-z0-9_-]{1,100}",
    }
    for field, pattern in expected.items():
        value = order.get(field)
        if not isinstance(value, str) or re.fullmatch(pattern, value) is None:
            raise MacPaymentValidationError("Invalid order " + field)
    if (order.get("environment") != environment or order.get("billing_type") != "PIX"
            or order.get("currency") != "BRL" or order.get("status") != "bound"):
        raise MacPaymentValidationError("Invalid order state")
    if order.get("external_reference") != "iveplay-mac-" + order["order_id"]:
        raise MacPaymentValidationError("Invalid order reference")
    if type(order.get("amount_cents")) is not int or order["amount_cents"] <= 0:
        raise MacPaymentValidationError("Invalid order amount")
    # Avoid float rounding; the provider JSON parser must use parse_float=Decimal.
    value = payment.get("value")
    if type(value) not in (int, Decimal):
        raise MacPaymentValidationError("Invalid payment amount type")
    try:
        cents = Decimal(value) * 100
        if not cents.is_finite() or cents != cents.to_integral_value():
            raise MacPaymentValidationError("Invalid payment amount")
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise MacPaymentValidationError("Invalid payment amount") from exc
    checks = (
        payment.get("id") == order["payment_id"],
        payment.get("status") == "RECEIVED",
        payment.get("deleted") is False,
        payment.get("externalReference") == order["external_reference"],
        payment.get("customer") == order["customer_id"],
        payment.get("billingType") == "PIX",
        cents == order["amount_cents"],
    )
    if not all(checks):
        raise MacPaymentValidationError("Payment does not match order")
    return {
        "order_id": order["order_id"],
        "payment_id": order["payment_id"],
        "installation_id": order["installation_id"],
        "seller_id": order["seller_id"],
        "amount_cents": order["amount_cents"],
        "environment": environment,
        "verified": True,
    }
