"""Internal MAC Sandbox charge reservation and binding. No license grants."""
import os
import re
import time
import json
import urllib.request
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo
from google.cloud import firestore
from asaas_payment_reconciliation import NoRedirect, ReconciliationError, retrieve_payment
from firestore_devices import authenticated_device, _activation_quote_in_transaction

def configuration():
    key = os.environ.get("ASAAS_API_KEY","").strip()
    customer = os.environ.get("IVEPLAY_ASAAS_TEST_CUSTOMER_ID","")
    if (os.environ.get("ASAAS_ENVIRONMENT")!="sandbox"
            or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION")!="yes"
            or os.environ.get("IVEPLAY_ASAAS_MAC_CHECKOUT_ENABLED")!="yes"
            or not key.startswith("$aact_hmlg_")
            or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer)):
        raise ReconciliationError("MAC Sandbox checkout disabled")
    return key,customer

def match_payment(payment,payment_id,binding,status):
    value=payment.get("value")
    if (payment.get("id")!=payment_id or payment.get("status")!=status
            or payment.get("deleted") is not False or payment.get("billingType")!="PIX"
            or payment.get("customer")!=binding["customer_id"]
            or payment.get("externalReference")!=binding["external_reference"]
            or type(value) not in (int,Decimal) or not Decimal(value).is_finite()
            or Decimal(value)*100!=binding["amount_cents"]):
        raise ReconciliationError("MAC Sandbox payment mismatch")

def verified_net_cents(payment, payment_id, binding):
    """Use the provider's independently retrieved RECEIVED payment, not webhook values."""
    match_payment(payment,payment_id,binding,"RECEIVED")
    value=payment.get("netValue")
    if type(value) not in (int,Decimal) or not Decimal(value).is_finite():
        raise ReconciliationError("Invalid provider net amount")
    cents=Decimal(value)*100
    if cents!=cents.to_integral_value() or not 0<=cents<=binding["amount_cents"]:
        raise ReconciliationError("Invalid provider net amount")
    return {"gross_cents":binding["amount_cents"],"net_cents":int(cents),
            "provider_fee_cents":binding["amount_cents"]-int(cents)}

def create_mac_sandbox_charge(client,*,order_id,installation_id=None,device_key=None,checkout_token=None):
    """Internal only; reserve before issuing the POST and never retry blindly."""
    key,customer=configuration()
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    order_ref=client.collection("activation_checkout_orders").document(order_id)
    binding_ref=client.collection("private_asaas_mac_orders").document(order_id)
    reference="iveplay-mac-"+order_id
    def authenticate(tx):
        if checkout_token is not None:
            if installation_id is not None or device_key is not None:
                raise ValueError("Mixed checkout credentials")
            from firestore_devices import authenticated_checkout_session
            ident,_,device=authenticated_checkout_session(client,tx,order_id,checkout_token)
            return ident,device
        _,device=authenticated_device(client,tx,installation_id,device_key)
        return installation_id,device
    @firestore.transactional
    def reserve(tx):
        now=int(time.time())
        ident,device=authenticate(tx)
        order=order_ref.get(transaction=tx).to_dict() or {}
        quote=_activation_quote_in_transaction(client,tx,device,now,order.get("plan_months"))
        pointer=client.collection("activation_order_pending").document(ident).get(transaction=tx).to_dict() or {}
        existing=binding_ref.get(transaction=tx).to_dict()
        expected={"installation_id":ident,"seller_id":device["owner_id"],
                  "key_hash":device["key_hash"],"license_expires_at":device.get("expires_at")}
        expected.update({k:quote[k] for k in ("app","mac","amount_cents","currency","duration_days","plan_months","operation")})
        if (pointer.get("order_id")!=order_id or any(order.get(k)!=v for k,v in expected.items())
                or type(order.get("expires_at")) is not int or order["expires_at"]<=now
                or order.get("access_granted") is not False or not 500<=quote["amount_cents"]<=10000):
            raise ReconciliationError("MAC Sandbox order unavailable")
        if existing is not None:
            raise ReconciliationError("Existing charge requires reconciliation")
        if order.get("status")!="staged" or order.get("payment_available") is not False:
            raise ReconciliationError("MAC Sandbox order unavailable")
        binding={"order_id":order_id,"installation_id":ident,"seller_id":device["owner_id"],
                 "amount_cents":quote["amount_cents"],"duration_days":quote["duration_days"],
                 "plan_months":quote["plan_months"],"customer_id":customer,
                 "external_reference":reference,"billing_type":"PIX","environment":"sandbox",
                 "status":"reserved","created_at":now,
                 **{k:expected[k] for k in ("key_hash","license_expires_at","app","mac","currency","operation")}}
        tx.create(binding_ref,binding)
        tx.update(order_ref,{"status":"sandbox_charge_reserved"})
        return binding
    binding=reserve(client.transaction())
    due=(datetime.now(ZoneInfo("America/Sao_Paulo")).date()+timedelta(days=1)).isoformat()
    data={"customer":customer,"billingType":"PIX","value":binding["amount_cents"]/100,
          "dueDate":due,"externalReference":reference,"description":"IVEPLAY MAC - TESTE SANDBOX - SEM VALOR REAL"}
    req=urllib.request.Request("https://api-sandbox.asaas.com/v3/payments",
        data=json.dumps(data).encode("utf-8"),method="POST",
        headers={"access_token":key,"Content-Type":"application/json","User-Agent":"IVEPLAY/1.0"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=10) as response:
            raw=response.read(131073)
            if response.status not in (200,201) or len(raw)>131072:
                raise ReconciliationError("Unexpected response")
            result=json.loads(raw)
        payment_id=result.get("id") if isinstance(result,dict) else None
        if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
            raise ReconciliationError("Invalid payment ID")
        binding_ref.update({"payment_id":payment_id,"status":"created_unbound"})
        match_payment(retrieve_payment(payment_id),payment_id,binding,"PENDING")
        @firestore.transactional
        def bind(tx):
            current=binding_ref.get(transaction=tx).to_dict() or {}
            order=order_ref.get(transaction=tx).to_dict() or {}
            index=client.collection("private_asaas_mac_payment_ids").document(payment_id)
            prior=index.get(transaction=tx).to_dict()
            ident,device=authenticate(tx)
            pointer=client.collection("activation_order_pending").document(ident).get(transaction=tx).to_dict() or {}
            now=int(time.time())
            quote=_activation_quote_in_transaction(client,tx,device,now,binding["plan_months"])
            order_keys=("installation_id","seller_id","key_hash","license_expires_at","app","mac",
                        "currency","operation","amount_cents","duration_days","plan_months")
            if (current.get("status")!="created_unbound" or current.get("payment_id")!=payment_id
                    or any(current.get(k)!=v for k,v in binding.items() if k!="status")
                    or order.get("status")!="sandbox_charge_reserved" or prior is not None
                    or pointer.get("order_id")!=order_id
                    or order.get("access_granted") is not False or order.get("payment_available") is not False
                    or type(order.get("expires_at")) is not int or order["expires_at"]<=now
                    or any(order.get(k)!=binding[k] for k in order_keys)
                    or device.get("owner_id")!=binding["seller_id"] or device.get("key_hash")!=binding["key_hash"]
                    or device.get("expires_at")!=binding["license_expires_at"]
                    or any(quote.get(k)!=binding[k] for k in
                           ("app","mac","currency","operation","amount_cents","duration_days","plan_months"))):
                raise ReconciliationError("MAC Sandbox binding conflict")
            tx.create(index,{"order_id":order_id})
            tx.update(binding_ref,{"status":"bound"})
            tx.update(order_ref,{"status":"sandbox_charge_bound"})
        bind(client.transaction())
    except Exception:
        # Preserve reservation and any known payment ID. Never resend the POST.
        raise ReconciliationError("MAC Sandbox charge requires reconciliation") from None
    return {"order_id":order_id,"payment_id":payment_id,"amount_cents":binding["amount_cents"],
            "environment":"sandbox","access_granted":False}

def record_mac_sandbox_receipt(client, *, order_id, checkout_token=None):
    """Independently reconcile a bound Sandbox payment, once. Evidence only:
    never move real funds, change a license, or credit a spendable wallet.
    """
    _,customer=configuration()
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    binding_ref=client.collection("private_asaas_mac_orders").document(order_id)
    order_ref=client.collection("activation_checkout_orders").document(order_id)
    binding=binding_ref.get().to_dict() or {}
    payment_id=binding.get("payment_id")
    if (binding.get("order_id")!=order_id or binding.get("environment")!="sandbox"
            or binding.get("status")!="bound" or binding.get("billing_type")!="PIX"
            or binding.get("customer_id")!=customer
            or binding.get("external_reference")!="iveplay-mac-"+order_id
            or not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id)):
        raise ReconciliationError("Missing bound MAC payment")
    from firestore_devices import MAC_LICENSE_PLANS
    months=binding.get("plan_months")
    if (type(months) is not int or months not in MAC_LICENSE_PLANS
            or (binding.get("duration_days"),binding.get("amount_cents"))!=MAC_LICENSE_PLANS[months]):
        raise ReconciliationError("Invalid MAC payment terms")
    amounts=verified_net_cents(retrieve_payment(payment_id),payment_id,binding)
    receipt_ref=client.collection("private_asaas_mac_receipts").document(payment_id)
    index=client.collection("private_asaas_mac_payment_ids").document(payment_id)
    evidence={**amounts,"order_id":order_id,"payment_id":payment_id,
              "seller_id":binding["seller_id"],"installation_id":binding["installation_id"],
              "plan_months":months,"duration_days":binding["duration_days"],
              "environment":"sandbox","access_granted":False,"wallet_credited":False}
    @firestore.transactional
    def record(tx):
        if checkout_token is not None:
            from firestore_devices import authenticated_checkout_session
            ident,_,device=authenticated_checkout_session(client,tx,order_id,checkout_token)
            if ident!=binding["installation_id"] or device.get("owner_id")!=binding["seller_id"]:
                raise ReconciliationError("MAC receipt ownership conflict")
        current=binding_ref.get(transaction=tx).to_dict() or {}
        order=order_ref.get(transaction=tx).to_dict() or {}
        owner=index.get(transaction=tx).to_dict() or {}
        previous=receipt_ref.get(transaction=tx).to_dict()
        if (current!=binding or owner.get("order_id")!=order_id
                or order.get("status")!="sandbox_charge_bound"
                or any(order.get(k)!=binding.get(k) for k in
                    ("installation_id","seller_id","amount_cents","duration_days","plan_months"))):
            raise ReconciliationError("MAC receipt binding conflict")
        if previous is not None:
            if any(previous.get(k)!=v for k,v in evidence.items()):
                raise ReconciliationError("MAC receipt evidence conflict")
            return {**evidence,"replayed":True}
        tx.create(receipt_ref,{**evidence,"verified_at":int(time.time())})
        return {**evidence,"replayed":False}
    return record(client.transaction())


def complete_browser_mac_sandbox_order(client, *, order_id, checkout_token):
    """Complete a paid browser checkout in the disposable emulator only.
    Reconcile with Asaas before granting simulated access; resume a prior
    fulfillment without another provider charge or license extension.
    """
    from firestore_wallet_simulation import _guard, complete_mac_sandbox_checkout
    from firestore_devices import authenticated_checkout_session
    _guard(client)
    configuration()
    @firestore.transactional
    def authorize(tx):
        ident,_,_=authenticated_checkout_session(client,tx,order_id,checkout_token,allow_fulfilled=True)
        order=client.collection("activation_checkout_orders").document(order_id).get(transaction=tx).to_dict() or {}
        return ident,order
    _,order=authorize(client.transaction())
    if order.get("status")=="sandbox_charge_bound":
        record_mac_sandbox_receipt(client,order_id=order_id,checkout_token=checkout_token)
    elif order.get("status")!="fulfilled_simulation":
        raise ReconciliationError("MAC Sandbox order has no confirmed payment")
    _,order=authorize(client.transaction())
    try:
        result=complete_mac_sandbox_checkout(client,order_id)
    except (ValueError,RuntimeError) as exc:
        raise ReconciliationError("MAC Sandbox fulfillment requires verification") from exc
    authorize(client.transaction())
    return {**result,"environment":"sandbox","amount_cents":order["amount_cents"],
            "wallet_credited":False,"simulated_wallet_completed":True}
