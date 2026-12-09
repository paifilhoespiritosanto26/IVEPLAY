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
    return _retrieve_qr(key,payment_id,amount)


def _retrieve_qr(key,payment_id,amount):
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


def _read_current_mac_binding(client, *, order_id, customer, installation_id=None, device_key=None, checkout_token=None):
    """Read and validate a current, device-bound checkout."""
    import time
    from google.cloud import firestore
    from firestore_devices import authenticated_device, authenticated_checkout_session, _activation_quote_in_transaction
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    @firestore.transactional
    def read(tx):
        now=int(time.time())
        if checkout_token is not None:
            if installation_id is not None or device_key is not None:
                raise ValueError("Mixed checkout credentials")
            ident,_,device=authenticated_checkout_session(client,tx,order_id,checkout_token)
        else:
            ident=installation_id
            _,device=authenticated_device(client,tx,ident,device_key)
        binding=client.collection("private_asaas_mac_orders").document(order_id).get(transaction=tx).to_dict() or {}
        order=client.collection("activation_checkout_orders").document(order_id).get(transaction=tx).to_dict() or {}
        pointer=client.collection("activation_order_pending").document(ident).get(transaction=tx).to_dict() or {}
        payment_id=binding.get("payment_id")
        if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
            raise ReconciliationError("MAC payment unavailable")
        index=client.collection("private_asaas_mac_payment_ids").document(payment_id).get(transaction=tx).to_dict() or {}
        quote=_activation_quote_in_transaction(client,tx,device,now,binding.get("plan_months"))
        expected={"installation_id":ident,"seller_id":device.get("owner_id"),
                  "key_hash":device.get("key_hash"),"license_expires_at":device.get("expires_at")}
        expected.update({k:quote[k] for k in ("app","mac","currency","operation","amount_cents","duration_days","plan_months")})
        if (binding.get("order_id")!=order_id or binding.get("status")!="bound"
                or binding.get("environment")!="sandbox" or binding.get("billing_type")!="PIX"
                or binding.get("customer_id")!=customer or binding.get("external_reference")!="iveplay-mac-"+order_id
                or order.get("status")!="sandbox_charge_bound" or order.get("access_granted") is not False
                or order.get("payment_available") is not False
                or type(order.get("expires_at")) is not int or order["expires_at"]<=now
                or pointer.get("order_id")!=order_id or index.get("order_id")!=order_id
                or any(row.get(k)!=v for row in (binding,order) for k,v in expected.items())):
            raise ReconciliationError("MAC payment unavailable")
        return binding
    return read(client.transaction())


def get_mac_sandbox_pix_qr(client, *, order_id, installation_id=None, device_key=None, checkout_token=None):
    """Internal MAC QR lookup; requires device proof, never initiates payment."""
    from asaas_mac_checkout import configuration, match_payment
    key,customer=configuration()
    def read():
        return _read_current_mac_binding(client,order_id=order_id,
            installation_id=installation_id,device_key=device_key,customer=customer,checkout_token=checkout_token)
    binding=read()
    payment_id=binding["payment_id"]
    match_payment(retrieve_payment(payment_id),payment_id,binding,"PENDING")
    result=_retrieve_qr(key,payment_id,binding["amount_cents"])
    if read()!=binding:
        raise ReconciliationError("MAC payment changed")
    return {**result,"order_id":order_id,"access_granted":False,"wallet_credited":False}


def get_mac_sandbox_payment_status(client, *, order_id, installation_id=None, device_key=None, checkout_token=None):
    """Read-only provider status for the current authenticated MAC order.
    A received payment is not a license grant. No money or access is changed.
    """
    from asaas_mac_checkout import configuration, match_payment, verified_net_cents
    _,customer=configuration()
    def read():
        return _read_current_mac_binding(client,order_id=order_id,
            installation_id=installation_id,device_key=device_key,customer=customer,checkout_token=checkout_token)
    binding=read()
    payment_id=binding["payment_id"]
    payment=retrieve_payment(payment_id)
    status=payment.get("status")
    if status=="PENDING":
        match_payment(payment,payment_id,binding,"PENDING")
    elif status=="RECEIVED":
        verified_net_cents(payment,payment_id,binding)
    else:
        raise ReconciliationError("MAC payment requires reconciliation")
    if read()!=binding:
        raise ReconciliationError("MAC payment changed")
    return {"environment":"sandbox","order_id":order_id,"amount_cents":binding["amount_cents"],
            "status":"received_sandbox" if status=="RECEIVED" else "pending_sandbox",
            "access_granted":False,"wallet_credited":False}
