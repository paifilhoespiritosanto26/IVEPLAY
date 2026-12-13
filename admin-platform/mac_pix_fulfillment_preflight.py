"""Side-effect-free preflight for an eventual atomic MAC PIX fulfillment.

Not an authorization boundary by itself. Caller MUST reread and validate all
documents inside the same Firestore transaction before writing anything.
"""
from mac_pix_payment_validation import MacPaymentValidationError

PLANS = {3: (90, 500), 6: (180, 1000), 12: (365, 2000)}


def plan_mac_fulfillment(*, receipt, order, binding, device, payment_index, prior_event=None):
    """Return an immutable transaction intent; never grant access or debit credits."""
    if not all(isinstance(x, dict) for x in (receipt, order, binding, device, payment_index)):
        raise MacPaymentValidationError("Missing fulfillment records")
    if receipt.get("environment") != "production" or receipt.get("verified") is not True:
        raise MacPaymentValidationError("Production verified receipt required")
    order_id = receipt.get("order_id")
    payment_id = receipt.get("payment_id")
    seller = receipt.get("seller_id")
    installation = receipt.get("installation_id")
    if (order.get("order_id") != order_id
            or binding.get("order_id") != order_id
            or binding.get("payment_id") != payment_id
            or payment_index.get("order_id") != order_id):
        raise MacPaymentValidationError("Payment binding mismatch")
    if any(row.get("seller_id") != seller or row.get("installation_id") != installation
           for row in (order, binding)):
        raise MacPaymentValidationError("Installation binding mismatch")
    if (order.get("payment_id") not in (None, payment_id)
            or binding.get("billing_type") != "PIX"
            or binding.get("currency") != "BRL"
            or binding.get("external_reference") != "iveplay-mac-" + order_id
            or order.get("environment") != "production"
            or binding.get("environment") != "production"
            or order.get("status") != "bound"
            or binding.get("status") != "bound"
            or order.get("amount_cents") != receipt.get("amount_cents")
            or binding.get("amount_cents") != receipt.get("amount_cents")):
        raise MacPaymentValidationError("Order not eligible")
    months = order.get("plan_months")
    if (type(months) is not int or months not in PLANS
            or binding.get("plan_months") != months
            or order.get("duration_days") != PLANS[months][0]
            or binding.get("duration_days") != PLANS[months][0]
            or receipt.get("amount_cents") != PLANS[months][1]):
        raise MacPaymentValidationError("Plan mismatch")
    if (order.get("app") != binding.get("app")
            or order.get("mac") != binding.get("mac")
            or order.get("key_hash") != binding.get("key_hash")
            or order.get("license_expires_at") != binding.get("license_expires_at")
            or device.get("owner_id") != seller
            or device.get("app") != binding.get("app")
            or device.get("mac") != binding.get("mac")
            or device.get("key_hash") != binding.get("key_hash")
            or device.get("expires_at") != binding.get("license_expires_at")
            or device.get("blocked") or device.get("retired")
            or device.get("archived_at") or device.get("recovery_pending")
            or device.get("license_kind") == "founder_permanent"
            or binding.get("operation") not in ("activation", "renewal")
            or order.get("operation") != binding.get("operation")
            or binding.get("operation") != ("renewal" if device.get("license_kind") == "paid" else "activation")):
        raise MacPaymentValidationError("Device no longer eligible")
    if prior_event is not None:
        if not isinstance(prior_event, dict) or any(prior_event.get(k) != v for k, v in (
            ("order_id", order_id), ("payment_id", payment_id),
            ("installation_id", installation), ("seller_id", seller),
            ("plan_months", months))):
            raise MacPaymentValidationError("Fulfillment replay conflict")
        return {"replayed": True, "payment_id": payment_id, "order_id": order_id}
    return {"replayed": False, "payment_id": payment_id, "order_id": order_id,
            "installation_id": installation, "seller_id": seller,
            "plan_months": months, "duration_days": PLANS[months][0],
            "amount_cents": receipt["amount_cents"]}
