"""Internal Sandbox test only. No production URL, real settlement or access grants."""
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from google.cloud import firestore
import firestore_auth as auth
from asaas_payment_reconciliation import NoRedirect, ReconciliationError
from asaas_sandbox_charge_binding import bind_test_charge

def create_test_charge(client, *, seller_id, request_id):
    """Only a trusted founder workflow may invoke this helper."""
    key = os.environ.get("ASAAS_API_KEY", "").strip()
    customer = os.environ.get("IVEPLAY_ASAAS_TEST_CUSTOMER_ID", "")
    if (os.environ.get("ASAAS_ENVIRONMENT") != "sandbox"
            or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") != "yes"
            or os.environ.get("IVEPLAY_ASAAS_TEST_CHARGE") != "yes"
            or not key.startswith("$aact_hmlg_")):
        raise ReconciliationError("Sandbox charge creation disabled")
    if not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", customer):
        raise ValueError("Dedicated sandbox customer required")
    if not isinstance(request_id, str) or not re.fullmatch(r"[a-f0-9]{32}", request_id):
        raise ValueError("Invalid request ID")
    if not isinstance(seller_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller_id):
        raise ValueError("Invalid seller")
    billing_type = os.environ.get("IVEPLAY_ASAAS_TEST_BILLING_TYPE", "BOLETO")
    if billing_type not in ("BOLETO", "PIX"):
        raise ValueError("Invalid sandbox billing type")
    if billing_type == "PIX" and os.environ.get("IVEPLAY_ASAAS_TEST_PIX_ENABLED") != "yes":
        raise ReconciliationError("Sandbox PIX charge creation disabled")
    from asaas_sandbox_checkout_config import sandbox_checkout_config
    if not sandbox_checkout_config()["enabled"]:
        raise ReconciliationError("Sandbox checkout disabled")
    reference = "iveplay-sandbox-" + request_id
    doc = client.collection("private_asaas_test_charge_requests").document(request_id)
    @firestore.transactional
    def reserve(tx):
        now = int(time.time())
        actor = auth.account_chain(client, tx, seller_id, now)[seller_id]
        if actor.get("role") != "super_admin":
            raise auth.AuthError("Founder only")
        if doc.get(transaction=tx).exists:
            raise ValueError("Request already used; reconcile manually")
        tx.create(doc, {"seller_id": seller_id, "customer_id": customer,
                        "amount_cents": 500, "external_reference": reference,
                        "billing_type": billing_type,
                        "status": "reserved", "created_at": now})
    reserve(client.transaction())
    due = (datetime.now(ZoneInfo("America/Sao_Paulo")).date() + timedelta(days=3)).isoformat()
    data = {"customer": customer, "billingType": billing_type, "value": 5,
            "dueDate": due, "externalReference": reference,
            "description": "IVEPLAY - TESTE SANDBOX - SEM VALOR REAL"}
    req = urllib.request.Request("https://api-sandbox.asaas.com/v3/payments",
        data=json.dumps(data).encode("utf-8"), method="POST",
        headers={"access_token": key, "User-Agent": "IVEPLAY/1.0",
                 "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            raw = response.read(131073)
            if response.status not in (200, 201) or len(raw) > 131072:
                raise ValueError("Unexpected response")
            row = json.loads(raw)
        payment_id = row.get("id") if isinstance(row, dict) else None
        if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id):
            raise ValueError("Invalid payment ID")
        doc.update({"status": "created_unbound", "payment_id": payment_id})
        bind_test_charge(client, payment_id, seller_id=seller_id, customer_id=customer,
                         external_reference=reference, amount_cents=500,
                         **({"billing_type": "PIX"} if billing_type == "PIX" else {}))
        doc.update({"status": "bound"})
        return {"payment_id": payment_id, "amount_cents": 500, "environment": "sandbox"}
    except Exception:
        # Keep reservation and any recorded payment ID for manual reconciliation.
        # Never automatically repeat a POST whose outcome may be ambiguous.
        raise ReconciliationError("Test charge outcome requires verification") from None
