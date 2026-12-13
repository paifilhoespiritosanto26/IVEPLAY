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
    if account_eligible is not True:
        raise MacPaymentValidationError("Caller authorization denied")
    if type(now) is not int or now <= 0:
        raise MacPaymentValidationError("Invalid reconciliation time")
    order = client.collection("activation_checkout_orders").document(order_id).get().to_dict()
    if not isinstance(order, dict) or order.get("order_id") != order_id:
        raise MacPaymentValidationError("Order not found")
    if order.get("environment") != "production" or order.get("status") != "bound":
        raise MacPaymentValidationError("Order not eligible")
    # The caller cannot grant seller eligibility with a boolean alone.
    # This remains a preflight read; the atomic adapter must eventually
    # recheck seller status inside its transaction before production use.
    seller_id = order.get("seller_id")
    if not isinstance(seller_id, str) or re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller_id) is None:
        raise MacPaymentValidationError("Invalid seller identity")
    seller = client.collection("accounts").document(seller_id).get().to_dict()
    if not isinstance(seller, dict) or seller.get("role") not in ("super_admin", "chef_master", "ultra_master", "master_revenda") or seller.get("blocked") is True or seller.get("status") != "active":
        raise MacPaymentValidationError("Seller not authorized in server records")
    # A trusted Asaas binding is required; never infer payment credentials
    # from a browser-visible checkout order alone.
    binding = client.collection("private_asaas_mac_orders").document(order_id).get().to_dict()
    if not isinstance(binding, dict) or binding.get("status") != "bound":
        raise MacPaymentValidationError("Verified provider binding required")
    for field in ("order_id", "seller_id", "installation_id", "amount_cents"):
        if binding.get(field) != order.get(field):
            raise MacPaymentValidationError("Order/binding mismatch: " + field)
    if binding.get("environment") != "production":
        raise MacPaymentValidationError("Production binding required")
    payment_order = dict(order, **{key: binding.get(key) for key in
                                ("payment_id", "customer_id", "billing_type",
                                 "currency", "external_reference")})
    if payment_order.get("payment_id") != order.get("payment_id"):
        raise MacPaymentValidationError("Order payment binding mismatch")
    receipt = payment_lookup(payment_order)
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
        client, receipt=receipt, account_eligible=True, now=now)
