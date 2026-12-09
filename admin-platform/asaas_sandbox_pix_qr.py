"""Founder-only Sandbox QR retrieval. No payment, wallet or access mutation."""
import base64
import binascii
import json
import os
import re
import urllib.request
from decimal import Decimal
from asaas_payment_reconciliation import NoRedirect, ReconciliationError, retrieve_payment


def get_bound_pix_qr(client, *, seller_id, payment_id):
    key = os.environ.get("ASAAS_API_KEY", "").strip()
    if (os.environ.get("ASAAS_ENVIRONMENT") != "sandbox"
            or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") != "yes"
            or os.environ.get("IVEPLAY_ASAAS_TEST_PIX_ENABLED") != "yes"
            or not key.startswith("$aact_hmlg_")):
        raise ReconciliationError("Sandbox PIX disabled")
    if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id):
        raise ValueError("Invalid payment ID")
    binding = client.collection("private_asaas_sandbox_bindings").document(payment_id).get().to_dict() or {}
    amount = binding.get("amount_cents")
    if (binding.get("environment") != "sandbox" or binding.get("purpose") != "panel_sale_test"
            or binding.get("seller_id") != seller_id or binding.get("billing_type") != "PIX"
            or type(amount) is not int or not 1 <= amount <= 10000
            or not isinstance(binding.get("customer_id"), str)
            or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", binding["customer_id"])
            or not isinstance(binding.get("external_reference"), str)
            or not re.fullmatch(r"iveplay-sandbox-[a-f0-9]{32}", binding["external_reference"])):
        raise ReconciliationError("Payment not bound to seller")
    payment = retrieve_payment(payment_id)
    value = payment.get("value")
    if (payment.get("status") != "PENDING" or payment.get("deleted") is not False
            or payment.get("billingType") != "PIX" or payment.get("customer") != binding["customer_id"]
            or payment.get("externalReference") != binding["external_reference"]
            or type(value) not in (int, Decimal) or not Decimal(value).is_finite()
            or Decimal(value) * 100 != amount):
        raise ReconciliationError("Payment mismatch")
    req = urllib.request.Request("https://api-sandbox.asaas.com/v3/payments/" + payment_id + "/pixQrCode",
        method="GET", headers={"access_token":key,"User-Agent":"IVEPLAY/1.0","Accept":"application/json"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
            raw = response.read(524289)
            if response.status != 200 or len(raw) > 524288:
                raise ValueError("Invalid response")
        data = json.loads(raw)
        image, payload, expiry = (data[k] for k in ("encodedImage","payload","expirationDate"))
        if not all(isinstance(v,str) for v in (image,payload,expiry)):
            raise ValueError("Invalid fields")
        if not 1 <= len(image) <= 500000 or not 1 <= len(payload) <= 2048 or not 1 <= len(expiry) <= 64:
            raise ValueError("Invalid field length")
        decoded = base64.b64decode(image, validate=True)
        if not decoded.startswith(b"\x89PNG\r\n\x1a\n") or any(ord(c)<32 or ord(c)>126 for c in payload):
            raise ValueError("Invalid QR data")
    except (OSError, ValueError, TypeError, KeyError, binascii.Error) as exc:
        raise ReconciliationError("QR lookup failed") from None
    return {"environment":"sandbox","payment_id":payment_id,"amount_cents":amount,
            "encodedImage":image,"payload":payload,"expirationDate":expiry}
