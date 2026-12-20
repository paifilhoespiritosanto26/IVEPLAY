"""Offline PIX reservation and binding contract; never calls Asaas or Firestore.

The future orchestrator must commit the reservation before a single provider
POST, then independently retrieve the payment and atomically bind the index.
A lost response must be reconciled, not retried by issuing a second charge.
"""
import re
from decimal import Decimal
from datetime import date
from mac_commercial_order_draft import draft_commercial_order
from mac_license_transition_preflight import MacTransitionError


def _check_order(order, device, now):
    if not isinstance(order, dict):
        raise MacTransitionError("Missing order")
    try:
        expected = draft_commercial_order(
            order_id=order["order_id"], installation_id=order["installation_id"],
            device=device, seller_id=order["seller_id"], customer_id=order["customer_id"],
            plan_months=order["plan_months"], now=order["created_at"],
            pricing_version=order.get("pricing_version"))
    except KeyError:
        raise MacTransitionError("Incomplete order") from None
    if type(now) is not int or now < order["created_at"]:
        raise MacTransitionError("Invalid checkout time")
    if any(type(order.get(k)) is not type(v) or order.get(k) != v
           for k, v in expected.items() if k != "status"):
        raise MacTransitionError("Order state changed")
    if device.get("trial_started_at") is not None and device["trial_started_at"] > now:
        raise MacTransitionError("Invalid trial state")


def reserve_pix(order, device, pending, *, now, due_date):
    _check_order(order, device, now)
    if (order.get("status") != "draft" or "payment_id" in order
            or "reserved_at" in order or "due_date" in order
            or pending != {"order_id": order["order_id"]}):
        raise MacTransitionError("Existing charge requires reconciliation")
    if not isinstance(due_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due_date):
        raise MacTransitionError("Invalid due date")
    try:
        date.fromisoformat(due_date)
    except ValueError:
        raise MacTransitionError("Invalid due date") from None
    payload = {
        "customer": order["customer_id"], "billingType": "PIX",
        "value": (order["amount_cents"] / 100 if order.get("pricing_version") else order["amount_cents"] // 100), "dueDate": due_date,
        "externalReference": order["external_reference"],
        "description": "IVEPLAY - licença de aplicativo",
    }
    return {"order_update": {"status": "charge_reserved", "reserved_at": now,
                              "due_date": due_date}, "provider_payload": payload}


def bind_pix(order, device, pending, retrieved_payment, prior_index, *, now):
    _check_order(order, device, now)
    if (order.get("status") != "charge_reserved" or "payment_id" in order
            or type(order.get("reserved_at")) is not int
            or not order["created_at"] <= order["reserved_at"] <= now
            or pending != {"order_id": order["order_id"]} or prior_index is not None
            or not isinstance(retrieved_payment, dict)):
        raise MacTransitionError("Payment binding conflict")
    payment_id = retrieved_payment.get("id")
    value = retrieved_payment.get("value")
    if (not isinstance(payment_id, str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id)
            or payment_id.startswith("pay_fixture_")
            or retrieved_payment.get("status") not in ("PENDING", "RECEIVED")
            or retrieved_payment.get("deleted") is not False
            or retrieved_payment.get("billingType") != "PIX"
            or retrieved_payment.get("customer") != order["customer_id"]
            or retrieved_payment.get("externalReference") != order["external_reference"]
            or retrieved_payment.get("dueDate") != order.get("due_date")
            or type(value) not in (int, Decimal) or not Decimal(value).is_finite()
            or Decimal(value) * 100 != order["amount_cents"]):
        raise MacTransitionError("Provider payment mismatch")
    return {"order_update": {"status": "payment_bound", "payment_id": payment_id,
                              "bound_at": now},
            "payment_index": {"order_id": order["order_id"]},
            "payment_id": payment_id}
