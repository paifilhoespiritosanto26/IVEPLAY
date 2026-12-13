"""Internal server-only Asaas -> Firestore emulator fulfillment harness.

NEVER expose this function as an API endpoint. Only a disposable demo-*
Firestore emulator can be modified. Production Asaas lookup is injected in
tests and is not contacted. The receipt cannot be supplied by a client.
"""
import re

from mac_pix_payment_validation import MacPaymentValidationError
from mac_pix_asaas_production_lookup import fetch_verified_production_mac_payment
from mac_pix_emulator_atomic_fulfillment import fulfill_mac_pix_emulator_only
from firestore_wallet_simulation import _guard


def reconcile_and_fulfill_emulator_only(client, order_id, *,
                                        account_eligible, now,
                                        payment_lookup=fetch_verified_production_mac_payment):
    _guard(client)
    if not isinstance(order_id, str) or re.fullmatch(r"[a-f0-9]{64}", order_id) is None:
        raise MacPaymentValidationError("Invalid order ID")
    if account_eligible is not True or type(now) is not int or now <= 0:
        raise MacPaymentValidationError("Seller authorization required")
    order = client.collection("activation_checkout_orders").document(order_id).get().to_dict()
    if not isinstance(order, dict) or order.get("order_id") != order_id:
        raise MacPaymentValidationError("Order not found")
    if order.get("environment") != "production" or order.get("status") != "bound":
        raise MacPaymentValidationError("Order not eligible")
    receipt = payment_lookup(order)
    if (not isinstance(receipt, dict) or receipt.get("order_id") != order_id
            or receipt.get("environment") != "production"
            or receipt.get("verified") is not True):
        raise MacPaymentValidationError("Payment/order mismatch")
    # Compare the provider-verified identity with the stored order before any write.
    # The atomic adapter independently rechecks the complete binding in Firestore.
    for field in ("seller_id", "installation_id", "payment_id", "amount_cents"):
        if receipt.get(field) != order.get(field):
            raise MacPaymentValidationError("Verified payment identity mismatch: " + field)
    return fulfill_mac_pix_emulator_only(
        client, receipt=receipt, account_eligible=account_eligible, now=now)
