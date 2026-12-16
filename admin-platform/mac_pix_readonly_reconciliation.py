"""Internal read-only MAC PIX reconciliation preparation.

Fetches the order from server-controlled Firestore, verifies the payment with
Asaas directly, then inspects the corresponding Firestore snapshot. No license
writes, webhook routes, balance changes or activation side effects.
"""
import re
from mac_pix_payment_validation import MacPaymentValidationError
from mac_pix_asaas_production_lookup import fetch_verified_production_mac_payment
from mac_pix_firestore_inspection import inspect_mac_pix_transaction


def inspect_verified_mac_pix_order(client, order_id, *, account_eligible, now):
    if not isinstance(order_id, str) or re.fullmatch(r"[0-9a-f]{64}", order_id) is None:
        raise MacPaymentValidationError("Invalid order ID")
    if account_eligible is not True or type(now) is not int or now <= 0:
        raise MacPaymentValidationError("Seller authorization required")
    order = client.collection("activation_checkout_orders").document(order_id).get().to_dict()
    if not isinstance(order, dict) or order.get("order_id") != order_id:
        raise MacPaymentValidationError("Order not found")
    if order.get("environment") != "production" or order.get("status") != "bound":
        raise MacPaymentValidationError("Order not eligible")
    # Payment evidence comes from Asaas, never from a browser or webhook body.
    receipt = fetch_verified_production_mac_payment(order)
    if receipt["order_id"] != order_id:
        raise MacPaymentValidationError("Payment/order mismatch")
    return inspect_mac_pix_transaction(
        client, receipt=receipt, account_eligible=account_eligible, now=now)
