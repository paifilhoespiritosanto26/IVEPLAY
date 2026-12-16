"""Verify an already committed MAC fulfillment without modifying Firestore.

All documents MUST be read in the same Firestore transaction as the caller's
decision. This module never trusts a client-provided event or receipt.
"""
from mac_pix_payment_validation import MacPaymentValidationError


def verify_committed_mac_fulfillment(*, receipt, order, binding, device,
                                     payment_index, event):
    rows = (receipt, order, binding, device, payment_index, event)
    if any(not isinstance(row, dict) for row in rows):
        raise MacPaymentValidationError("Missing committed fulfillment proof")
    if receipt.get("verified") is not True or receipt.get("environment") != "production":
        raise MacPaymentValidationError("Unverified production payment")
    oid, pid = receipt.get("order_id"), receipt.get("payment_id")
    seller, installation = receipt.get("seller_id"), receipt.get("installation_id")
    if (not isinstance(oid, str) or not isinstance(pid, str)
            or not isinstance(seller, str) or not isinstance(installation, str)):
        raise MacPaymentValidationError("Invalid identity")
    if (order.get("order_id") != oid or order.get("status") != "fulfilled"
            or order.get("fulfillment_id") != pid
            or order.get("environment") != "production"
            or binding.get("order_id") != oid or binding.get("payment_id") != pid
            or binding.get("environment") != "production"
            or payment_index.get("order_id") != oid):
        raise MacPaymentValidationError("Committed binding mismatch")
    for row in (order, binding, event):
        if row.get("seller_id") != seller or row.get("installation_id") != installation:
            raise MacPaymentValidationError("Committed ownership mismatch")
    if (event.get("order_id") != oid or event.get("payment_id") != pid
            or event.get("amount_cents") != receipt.get("amount_cents")
            or event.get("plan_months") != order.get("plan_months")
            or binding.get("plan_months") != order.get("plan_months")
            or order.get("amount_cents") != receipt.get("amount_cents")
            or binding.get("amount_cents") != receipt.get("amount_cents")
            or device.get("app") != binding.get("app")
            or device.get("mac") != binding.get("mac")
            or device.get("key_hash") != binding.get("key_hash")
            or device.get("owner_id") != seller
            or device.get("license_kind") not in ("paid", "founder_permanent")):
        raise MacPaymentValidationError("Committed event mismatch")
    expiry = event.get("expires_at")
    if (type(expiry) is not int or expiry <= 0
            or type(device.get("expires_at")) is not int
            or device["expires_at"] < expiry):
        raise MacPaymentValidationError("Committed expiry mismatch")
    return {"replayed": True, "order_id": oid, "payment_id": pid,
            "installation_id": installation, "expires_at": expiry, "writes": {}}
