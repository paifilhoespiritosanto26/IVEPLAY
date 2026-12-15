"""Read-only commercial PIX QR contract; no network or database writes.

Call only with authenticated commercial checkout snapshots. Re-read the
order/index after fetching from the provider before returning the QR.
"""
import base64
import binascii
import re
from decimal import Decimal
from datetime import datetime
from mac_commercial_pix_binding import _check_order
from mac_license_transition_preflight import MacTransitionError


def verify_pending_pix(order, device, pending, index, payment, *, now):
    _check_order(order, device, now)
    payment_id = order.get("payment_id")
    if (order.get("status") != "payment_bound"
            or not isinstance(payment_id, str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id)
            or payment_id.startswith("pay_fixture_")
            or pending != {"order_id": order["order_id"]}
            or index != {"order_id": order["order_id"]}
            or not isinstance(payment, dict)):
        raise MacTransitionError("PIX order unavailable")
    value = payment.get("value")
    if (payment.get("id") != payment_id or payment.get("status") != "PENDING"
            or payment.get("deleted") is not False or payment.get("billingType") != "PIX"
            or payment.get("customer") != order["customer_id"]
            or payment.get("externalReference") != order["external_reference"]
            or payment.get("dueDate") != order.get("due_date")
            or type(value) not in (int, Decimal) or not Decimal(value).is_finite()
            or Decimal(value) * 100 != order["amount_cents"]):
        raise MacTransitionError("Pending PIX does not match order")
    return payment_id


def format_pix_qr(order, device, pending, index, payment, qr, *, now):
    payment_id = verify_pending_pix(order, device, pending, index, payment, now=now)
    if not isinstance(qr, dict):
        raise MacTransitionError("Invalid PIX QR")
    image, payload, expiry = (qr.get(k) for k in ("encodedImage", "payload", "expirationDate"))
    if (not all(isinstance(v, str) for v in (image, payload, expiry))
            or not 1 <= len(image) <= 500000 or not 1 <= len(payload) <= 2048
            or not 1 <= len(expiry) <= 64
            or not payload.startswith("000201")
            or any(ord(c) < 32 or ord(c) > 126 for c in payload)):
        raise MacTransitionError("Invalid PIX QR fields")
    try:
        decoded = base64.b64decode(image, validate=True)
        if not decoded.startswith(bytes.fromhex("89504e470d0a1a0a")):
            raise ValueError()
        # Asaas may return local Sao Paulo time without an offset.
        from zoneinfo import ZoneInfo
        deadline = datetime.fromisoformat(expiry)
        if deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=ZoneInfo("America/Sao_Paulo"))
        if deadline.timestamp() <= now:
            raise ValueError()
    except (ValueError, TypeError, OverflowError, binascii.Error):
        raise MacTransitionError("Invalid or expired PIX QR") from None
    return {"environment": "production", "order_id": order["order_id"],
            "payment_id": payment_id, "amount_cents": order["amount_cents"],
            "encodedImage": image, "payload": payload, "expirationDate": expiry,
            "status": "pending", "access_granted": False}
