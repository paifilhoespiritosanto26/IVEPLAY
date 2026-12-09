"""Asaas Sandbox bridge for isolated panel-sale emulator orders.
No production payments, account creation or spendable balance changes.
"""
import json
import os
import re
import time
import urllib.request
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from google.cloud import firestore
from firestore_auth import AuthError,ref,digest,account_chain
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard
from asaas_mac_checkout import match_payment,verified_net_cents
from asaas_payment_reconciliation import NoRedirect,ReconciliationError,retrieve_payment


def configuration(client):
    _guard(client)
    key=os.environ.get("ASAAS_API_KEY","").strip()
    customer=os.environ.get("IVEPLAY_ASAAS_TEST_CUSTOMER_ID","")
    if (os.environ.get("ASAAS_ENVIRONMENT")!="sandbox"
            or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION")!="yes"
            or os.environ.get("IVEPLAY_ASAAS_PANEL_CHECKOUT_ENABLED")!="yes"
            or not key.startswith("$aact_hmlg_")
            or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer)):
        raise ReconciliationError("Panel Sandbox checkout disabled")
    return key,customer


def _order_id(offer_id,request_id):
    if (not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id)
            or not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{32}",request_id)):
        raise ValueError("Invalid checkout proof")
    return digest("panel-sale:"+offer_id+":"+request_id)


def _current(client,tx,offer_id,request_id,customer):
    oid=_order_id(offer_id,request_id)
    cid=digest("sim-panel-charge:"+oid)
    now=int(time.time())
    order=ref(client,"sim_panel_sale_orders",oid).get(transaction=tx).to_dict() or {}
    charge=ref(client,"sim_panel_sale_charges",cid).get(transaction=tx).to_dict() or {}
    registration=ref(client,"sim_panel_sale_registrations",oid).get(transaction=tx).to_dict() or {}
    offer=ref(client,"sim_panel_sale_offers",offer_id).get(transaction=tx).to_dict() or {}
    seller=order.get("seller_id")
    amount=order.get("price_cents")
    if (order.get("offer_id")!=offer_id or order.get("charge_id")!=cid
            or order.get("status")!="charge_prepared_simulation" or charge.get("status")!="unpaid_simulation"
            or order.get("payment_enabled") is not False or charge.get("payment_enabled") is not False
            or charge.get("order_id")!=oid or charge.get("seller_id")!=seller
            or type(amount) is not int or not 500<=amount<=100000
            or type(charge.get("amount_cents")) is not int or charge["amount_cents"]!=amount
            or order.get("currency")!="BRL" or charge.get("currency")!="BRL"
            or registration.get("order_id")!=oid or registration.get("status")!="pending_payment_simulation"
            or any(type(x.get("expires_at")) is not int or x["expires_at"]<=now for x in (order,charge,registration))
            or offer.get("active") is not True or offer.get("seller_id")!=seller
            or not isinstance(seller,str) or not seller):
        raise AuthError("Panel order unavailable")
    chain=account_chain(client,tx,seller,now)
    if not can_create_panel(chain[seller]["role"],order.get("role")):
        raise AuthError("Forbidden")
    days=order.get("days")
    if order.get("mode")=="monthly":
        if type(days) is not int or not 1<=days<=31 or any(a.get("expires_at") is not None and now+days*86400>a["expires_at"] for a in chain.values()):
            raise AuthError("Panel exceeds superior validity")
    elif order.get("mode")!="credits" or days is not None:
        raise AuthError("Invalid panel plan")
    return {"order_id":oid,"charge_id":cid,"offer_id":offer_id,"seller_id":seller,
            "amount_cents":amount,"currency":"BRL","role":order["role"],"mode":order["mode"],
            "days":days,"customer_id":customer,"external_reference":"iveplay-panel-"+oid,
            "billing_type":"PIX","environment":"sandbox","expires_at":min(x["expires_at"] for x in (order,charge,registration))}


def create_panel_sandbox_charge(client,*,offer_id,request_id):
    key,customer=configuration(client)
    oid=_order_id(offer_id,request_id)
    binding_ref=ref(client,"private_asaas_panel_orders",oid)
    @firestore.transactional
    def reserve(tx):
        expected=_current(client,tx,offer_id,request_id,customer)
        if binding_ref.get(transaction=tx).exists:
            raise ReconciliationError("Existing charge requires reconciliation")
        tx.create(binding_ref,{**expected,"status":"reserved","created_at":int(time.time())})
        return expected
    binding=reserve(client.transaction())
    payload={"customer":customer,"billingType":"PIX","value":binding["amount_cents"]/100,
             "dueDate":(datetime.now(ZoneInfo("America/Sao_Paulo")).date()+timedelta(days=1)).isoformat(),
             "externalReference":binding["external_reference"],"description":"IVEPLAY PAINEL - TESTE SANDBOX - SEM VALOR REAL"}
    request=urllib.request.Request("https://api-sandbox.asaas.com/v3/payments",method="POST",
        data=json.dumps(payload).encode(),headers={"access_token":key,"Content-Type":"application/json","User-Agent":"IVEPLAY/1.0"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request,timeout=10) as response:
            raw=response.read(131073)
            if response.status not in (200,201) or len(raw)>131072:
                raise ValueError("Invalid response")
        data=json.loads(raw)
        payment_id=data.get("id") if isinstance(data,dict) else None
        if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
            raise ValueError("Invalid payment")
        binding_ref.update({"status":"created_unbound","payment_id":payment_id})
        match_payment(retrieve_payment(payment_id),payment_id,binding,"PENDING")
        @firestore.transactional
        def bind(tx):
            current=_current(client,tx,offer_id,request_id,customer)
            saved=binding_ref.get(transaction=tx).to_dict() or {}
            index=ref(client,"private_asaas_panel_payment_ids",payment_id)
            mac_index=ref(client,"private_asaas_mac_payment_ids",payment_id)
            if (current!=binding or saved.get("status")!="created_unbound" or saved.get("payment_id")!=payment_id
                    or any(saved.get(k)!=v for k,v in binding.items())
                    or index.get(transaction=tx).exists or mac_index.get(transaction=tx).exists):
                raise ReconciliationError("Panel payment conflict")
            tx.create(index,{"order_id":oid})
            tx.update(binding_ref,{"status":"bound"})
        bind(client.transaction())
    except Exception:
        raise ReconciliationError("Panel charge requires reconciliation; do not repeat POST") from None
    return {"environment":"sandbox","order_id":oid,"amount_cents":binding["amount_cents"],
            "payment_enabled":False,"access_granted":False,"wallet_credited":False}


def _bound(client,offer_id,request_id,customer):
    @firestore.transactional
    def read(tx):
        expected=_current(client,tx,offer_id,request_id,customer)
        binding=ref(client,"private_asaas_panel_orders",expected["order_id"]).get(transaction=tx).to_dict() or {}
        pid=binding.get("payment_id")
        if (binding.get("status")!="bound" or any(binding.get(k)!=v for k,v in expected.items())
                or not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)):
            raise ReconciliationError("Panel charge unavailable")
        index=ref(client,"private_asaas_panel_payment_ids",pid).get(transaction=tx).to_dict() or {}
        if index.get("order_id")!=expected["order_id"]:
            raise ReconciliationError("Panel charge conflict")
        return binding
    return read(client.transaction())


def read_panel_sandbox_payment(client,*,offer_id,request_id,qr=False):
    key,customer=configuration(client)
    binding=_bound(client,offer_id,request_id,customer)
    pid=binding["payment_id"]
    payment=retrieve_payment(pid)
    status=payment.get("status")
    if status=="PENDING":
        match_payment(payment,pid,binding,"PENDING")
        result={"status":"pending_sandbox"}
        if qr:
            from asaas_sandbox_pix_qr import _retrieve_qr
            result.update(_retrieve_qr(key,pid,binding["amount_cents"]))
            result.pop("payment_id",None)
    elif status=="RECEIVED" and not qr:
        amounts=verified_net_cents(payment,pid,binding)
        result={"status":"received_sandbox",**amounts}
    else:
        raise ReconciliationError("Panel payment requires verification")
    if _bound(client,offer_id,request_id,customer)!=binding:
        raise ReconciliationError("Panel order changed")
    return {**result,"environment":"sandbox","order_id":binding["order_id"],
            "amount_cents":binding["amount_cents"],"payment_enabled":False,
            "access_granted":False,"wallet_credited":False}


def complete_panel_sandbox_checkout(client, *, offer_id, request_id):
    """Atomic, replay-safe fulfillment of a verified Sandbox order in a disposable emulator.
    The simulated buyer remains pending email verification. No live access or funds.
    """
    _,customer=configuration(client)
    from firestore_auth import username_key
    from firestore_wallet_simulation import FOUNDER
    oid=_order_id(offer_id,request_id)
    binding_ref=ref(client,"private_asaas_panel_orders",oid)
    result_ref=ref(client,"private_asaas_panel_fulfilled",oid)
    @firestore.transactional
    def replay(tx):
        previous=result_ref.get(transaction=tx).to_dict()
        if previous is None:
            return None
        binding=binding_ref.get(transaction=tx).to_dict() or {}
        if (binding.get("status")!="fulfilled" or binding.get("offer_id")!=offer_id
                or binding.get("customer_id")!=customer or previous.get("order_id")!=oid
                or previous.get("payment_id")!=binding.get("payment_id")):
            raise ReconciliationError("Panel fulfillment conflict")
        return previous
    def public(row):
        return {k:row[k] for k in ("order_id","environment","status","amount_cents",
                                  "gross_cents","net_cents","provider_fee_cents",
                                  "payment_enabled","access_granted","wallet_credited",
                                  "simulated_wallet_completed")}
    previous=replay(client.transaction())
    if previous is not None:
        return public(previous)
    binding=_bound(client,offer_id,request_id,customer)
    pid=binding["payment_id"]
    amounts=verified_net_cents(retrieve_payment(pid),pid,binding)
    @firestore.transactional
    def finish(tx):
        previous=result_ref.get(transaction=tx).to_dict()
        saved=binding_ref.get(transaction=tx).to_dict() or {}
        if previous is not None:
            if saved.get("status")!="fulfilled" or previous.get("payment_id")!=pid:
                raise ReconciliationError("Panel fulfillment conflict")
            return previous
        expected=_current(client,tx,offer_id,request_id,customer)
        index=ref(client,"private_asaas_panel_payment_ids",pid).get(transaction=tx).to_dict() or {}
        if (saved!=binding or any(binding.get(k)!=v for k,v in expected.items())
                or index.get("order_id")!=oid):
            raise ReconciliationError("Panel order changed")
        now=int(time.time())
        seller=binding["seller_id"]
        seller_row=ref(client,"accounts",seller).get(transaction=tx).to_dict() or {}
        order_ref=ref(client,"sim_panel_sale_orders",oid)
        charge_ref=ref(client,"sim_panel_sale_charges",binding["charge_id"])
        registration_ref=ref(client,"sim_panel_sale_registrations",oid)
        registration=registration_ref.get(transaction=tx).to_dict() or {}
        email=registration.get("email")
        if not isinstance(email,str) or not email.endswith("@example.invalid"):
            raise AuthError("Synthetic recipient required")
        account_id=digest("sim-panel-account:"+oid)[:32]
        account_ref=ref(client,"accounts",account_id)
        username_ref=ref(client,"usernames",username_key(registration["username"]))
        email_ref=ref(client,"account_emails",digest(email))
        fulfillment_ref=ref(client,"sim_panel_sale_fulfillments",oid)
        event_hash=digest("verified-panel-sandbox:"+pid)
        event_ref=ref(client,"sim_panel_sale_payment_events",event_hash)
        receipt_ref=ref(client,"private_asaas_panel_receipts",pid)
        deposit_ref=ref(client,"sim_sale_deposits",pid)
        wallet_id=FOUNDER if seller_row.get("role")=="super_admin" else seller
        wallet=ref(client,"sim_wallets",wallet_id)
        entry=wallet.collection("sale_entries").document(oid)
        credit_ref=ref(client,"credit_wallets",account_id)
        for target in (account_ref,username_ref,email_ref,fulfillment_ref,event_ref,
                       receipt_ref,deposit_ref,entry,credit_ref):
            if target.get(transaction=tx).exists:
                raise ReconciliationError("Panel fulfillment conflict")
        balance=wallet.get(transaction=tx).to_dict() or {}
        available,reserved=balance.get("available",0),balance.get("reserved",0)
        if any(type(v) is not int or v<0 for v in (available,reserved)):
            raise ReconciliationError("Invalid simulated wallet")
        expiry=now+binding["days"]*86400 if binding["mode"]=="monthly" else None
        if expiry is not None and expiry>binding["expires_at"]+binding["days"]*86400:
            raise ReconciliationError("Expired order")
        evidence={"order_id":oid,"charge_id":binding["charge_id"],"payment_id":pid,
                  "seller_id":seller,"currency":"BRL","source":"verified_asaas_sandbox",
                  "environment":"sandbox","amount_cents":binding["amount_cents"],
                  **amounts,"created_at":now}
        result={"order_id":oid,"payment_id":pid,"environment":"sandbox",
                "status":"pending_email_simulation","amount_cents":binding["amount_cents"],
                **amounts,"payment_enabled":False,"access_granted":False,
                "wallet_credited":False,"simulated_wallet_completed":True}
        tx.create(event_ref,evidence)
        tx.create(receipt_ref,evidence)
        tx.create(account_ref,{"id":account_id,"parent_id":seller,"role":binding["role"],
                  "mode":binding["mode"],"username":registration["username"],
                  "password_hash":registration["password_hash"],"full_name":registration["full_name"],
                  "email":email,"whatsapp":registration["whatsapp"],"status":"pending_email",
                  "email_verified":False,"expires_at":expiry,"created_at":now,
                  "source":"panel_sale_simulation"})
        tx.create(username_ref,{"account_id":account_id})
        tx.create(email_ref,{"account_id":account_id})
        tx.create(credit_ref,{"account_id":account_id,"balance":0,"unlimited_until":expiry})
        tx.create(fulfillment_ref,{"order_id":oid,"account_id":account_id,"event_id_hash":event_hash,
                  "status":"pending_email","payment_enabled":False,"wallet_credited":True})
        tx.update(registration_ref,{"status":"fulfilled_simulation","password_hash":firestore.DELETE_FIELD})
        tx.update(order_ref,{"status":"paid_simulation","paid_at":now,"fulfillment_status":"pending_email",
                             "account_id":account_id,"wallet_credited":True})
        tx.update(charge_ref,{"status":"paid_simulation","paid_at":now})
        tx.create(deposit_ref,{"seller":wallet_id,"amount":amounts["net_cents"],"environment":"simulation",
                   "source":"panel_sandbox","order_id":oid,"gross_cents":amounts["gross_cents"],
                   "provider_fee_cents":amounts["provider_fee_cents"],"created_at":now})
        tx.create(entry,{"kind":"panel_sale","amount":amounts["net_cents"],"event_hash":event_hash,
                        "seller_id":seller,"order_id":oid,"created_at":now,"mode":"simulation"})
        tx.set(wallet,{"available":available+amounts["net_cents"],"reserved":reserved},merge=True)
        tx.create(result_ref,result)
        tx.update(binding_ref,{"status":"fulfilled"})
        return result
    return public(finish(client.transaction()))
