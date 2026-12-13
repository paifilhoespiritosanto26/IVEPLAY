"""Read-only preflight for MAC checkout license transitions.

No Firestore writes, no wallet changes, no external calls. A successful
preflight is NOT authorization to grant access; the caller must independently
verify the production payment and recheck all records atomically.
"""
import re


class MacTransitionError(ValueError):
    pass


def preflight_mac_transition(validated, order, receipt, prior_event=None):
    if not all(isinstance(x, dict) for x in (validated, order, receipt)):
        raise MacTransitionError("Missing checkout records")
    # Sandbox receipts must NEVER activate real devices.
    if (validated.get("environment") != "production"
            or order.get("environment") != "production"
            or receipt.get("environment") != "production"):
        raise MacTransitionError("Production-only license transition")
    payment_id = validated.get("payment_id")
    order_id = order.get("order_id")
    if (not isinstance(payment_id, str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id)
            or not isinstance(order_id, str)
            or not re.fullmatch(r"[a-f0-9]{64}", order_id)):
        raise MacTransitionError("Invalid transaction identity")
    expected_reference = "iveplay-mac-" + order_id
    if (validated.get("external_reference") != expected_reference
            or order.get("external_reference") != expected_reference
            or receipt.get("external_reference") != expected_reference):
        raise MacTransitionError("Checkout reference mismatch")
    fields = ("seller_id", "installation_id", "plan_months",
              "duration_days", "amount_cents")
    # Validate each record independently; equality alone accepts missing fields
    # and Python's bool/int and float/int equivalence.
    plans = {3: (90, 500), 6: (180, 1000), 12: (365, 2000)}
    for row in (validated, order, receipt):
        seller, installation = row.get("seller_id"), row.get("installation_id")
        months, days, cents = (row.get(k) for k in
                               ("plan_months", "duration_days", "amount_cents"))
        if (not isinstance(seller, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller)
                or not isinstance(installation, str)
                or not re.fullmatch(r"[a-f0-9]{32}", installation)
                or any(type(v) is not int for v in (months, days, cents))
                or plans.get(months) != (days, cents)):
            raise MacTransitionError("Invalid MAC checkout terms")
    if (any(order.get(k) != validated.get(k) or receipt.get(k) != validated.get(k)
            for k in fields)
            or order.get("payment_id") != payment_id
            or receipt.get("payment_id") != payment_id
            or receipt.get("order_id") != order_id
            or receipt.get("verified") is not True
            or order.get("status") != "payment_verified"):
        raise MacTransitionError("Unverified checkout state")
    if receipt.get("verified_payment_id") != payment_id:
        raise MacTransitionError("Payment receipt identity mismatch")
    if prior_event is not None:
        if not isinstance(prior_event, dict):
            raise MacTransitionError("Invalid previous event")
        if (prior_event.get("payment_id") != payment_id
                or prior_event.get("order_id") != order_id
                or any(prior_event.get(k) != validated.get(k) for k in fields)):
            raise MacTransitionError("Conflicting duplicate payment")
        if (receipt.get("access_granted") is not True
                or receipt.get("wallet_credited") is not True):
            raise MacTransitionError("Replayed event has inconsistent fulfillment state")
        return {"replayed": True, "payment_id": payment_id, "order_id": order_id}
    if receipt.get("access_granted") is not False or receipt.get("wallet_credited") is not False:
        raise MacTransitionError("Payment receipt already fulfilled")
    return {"replayed": False, "payment_id": payment_id, "order_id": order_id}
