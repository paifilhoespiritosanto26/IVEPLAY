"""Bind a sandbox test charge to its server-created order, never to webhook data."""
import os
import re
import time
from google.cloud import firestore
import firestore_auth as auth
from asaas_payment_reconciliation import retrieve_payment
from decimal import Decimal

def bind_test_charge(client, payment_id, *, seller_id, customer_id, external_reference, amount_cents, billing_type=None):
    """Internal only: arguments must originate from a trusted test-order workflow."""
    if os.environ.get("ASAAS_ENVIRONMENT") != "sandbox" or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") != "yes":
        raise RuntimeError("Sandbox reconciliation disabled")
    if not isinstance(seller_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller_id):
        raise ValueError("Invalid seller")
    if not isinstance(customer_id, str) or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", customer_id):
        raise ValueError("Invalid customer")
    if not isinstance(external_reference, str) or not re.fullmatch(r"iveplay-sandbox-[a-f0-9]{32}", external_reference):
        raise ValueError("Invalid reference")
    if type(amount_cents) is not int or amount_cents <= 0 or amount_cents > 10000:
        raise ValueError("Invalid test amount")
    if billing_type is not None and billing_type not in ("PIX", "BOLETO"):
        raise ValueError("Invalid test billing type")
    payment = retrieve_payment(payment_id)
    value = payment.get("value")
    if (payment.get("status") != "PENDING" or payment.get("deleted") is not False
            or payment.get("customer") != customer_id or payment.get("externalReference") != external_reference
            or (billing_type is not None and payment.get("billingType") != billing_type)
            or type(value) not in (int, Decimal) or not Decimal(value).is_finite()
            or Decimal(value) * 100 != amount_cents):
        raise ValueError("Sandbox payment mismatch")
    expected = {"environment": "sandbox", "purpose": "panel_sale_test",
                "seller_id": seller_id, "customer_id": customer_id,
                "external_reference": external_reference, "amount_cents": amount_cents}
    if billing_type is not None:
        expected["billing_type"] = billing_type
    @firestore.transactional
    def apply(tx):
        now = int(time.time())
        auth.account_chain(client, tx, seller_id, now)
        doc = client.collection("private_asaas_sandbox_bindings").document(payment_id)
        existing = doc.get(transaction=tx).to_dict()
        if existing is not None:
            if any(existing.get(k) != v for k, v in expected.items()):
                raise ValueError("Binding conflict")
            return {"created": False}
        tx.create(doc, {**expected, "created_at": now})
        return {"created": True}
    return apply(client.transaction())
