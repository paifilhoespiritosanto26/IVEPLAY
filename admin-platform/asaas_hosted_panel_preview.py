"""Founder-only hosted Sandbox PIX for a seller offer. No activation or wallet mutation."""
import os,re,time,json,urllib.request
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from google.cloud import firestore
from firestore_auth import AuthError,ref,session_actor
from firestore_panel_sale_offer import offer_collection
from asaas_payment_reconciliation import ReconciliationError,NoRedirect,retrieve_payment
from asaas_mac_checkout import match_payment,verified_net_cents
from asaas_sandbox_pix_qr import _retrieve_qr

def config(client):
    if (os.getenv("IVEPLAY_HOSTED_PANEL_SANDBOX_ENABLED")!="yes"
            or os.getenv("ASAAS_ENVIRONMENT")!="sandbox"
            or os.getenv("IVEPLAY_ASAAS_RECONCILIATION")!="yes"
            or offer_collection(client)!="hosted_panel_offer_previews"):
        raise ReconciliationError("Hosted Sandbox disabled")
    key=os.getenv("ASAAS_API_KEY","").strip()
    customer=os.getenv("IVEPLAY_ASAAS_TEST_CUSTOMER_ID","")
    if not key.startswith("$aact_hmlg_") or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer):
        raise ReconciliationError("Sandbox unavailable")
    return key,customer

def operate(client,token,offer_id,action):
    key,customer=config(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id) or action not in ("prepare","refresh"):
        raise ValueError("Invalid request")
    doc=ref(client,"hosted_panel_sandbox_bindings",offer_id)
    view=ref(client,"hosted_panel_sandbox_views",offer_id)
    receipt=ref(client,"hosted_panel_sandbox_receipts",offer_id)
    limit=ref(client,"private_integrations","hosted_panel_sandbox_rate")
    def current(tx):
        ident,actor=session_actor(client,tx,token,int(time.time()))
        row=ref(client,"hosted_panel_offer_previews",offer_id).get(transaction=tx).to_dict() or {}
        if actor["role"]!="super_admin" or row.get("seller_id")!=ident or row.get("active") is not True or type(row.get("price_cents")) is not int or not 500<=row["price_cents"]<=10000:
            raise AuthError("Founder-owned offer required")
        return {"offer_id":offer_id,"seller_id":ident,"customer_id":customer,
                "amount_cents":row["price_cents"],"external_reference":"iveplay-hosted-panel-"+offer_id,
                "billing_type":"PIX","environment":"sandbox","role":row["role"],"mode":row["mode"],"days":row["days"]}
    @firestore.transactional
    def reserve(tx):
        expected=current(tx)
        old=doc.get(transaction=tx).to_dict()
        rate=limit.get(transaction=tx).to_dict() or {}
        now=int(time.time())
        if old is not None or now-rate.get("last",0)<300:
            raise ReconciliationError("Existing charge or cooldown; do not repeat POST")
        tx.create(doc,{**expected,"status":"reserved"})
        tx.set(limit,{"last":now})
        return expected
    if action=="prepare":
        expected=reserve(client.transaction())
        data={"customer":customer,"billingType":"PIX","value":expected["amount_cents"]/100,
              "dueDate":(datetime.now(ZoneInfo("America/Sao_Paulo")).date()+timedelta(days=1)).isoformat(),
              "externalReference":expected["external_reference"],"description":"IVEPLAY HOMOLOGACAO SEM VALOR REAL"}
        req=urllib.request.Request("https://api-sandbox.asaas.com/v3/payments",method="POST",data=json.dumps(data).encode(),headers={"access_token":key,"Content-Type":"application/json","User-Agent":"IVEPLAY/1.0"})
        try:
            with urllib.request.build_opener(NoRedirect()).open(req,timeout=10) as response:
                raw=response.read(131073)
                if response.status not in (200,201) or len(raw)>131072: raise ValueError("Invalid response")
            pid=json.loads(raw).get("id")
            if not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid): raise ValueError("Invalid payment")
            doc.update({"payment_id":pid,"status":"created_unbound"})
            match_payment(retrieve_payment(pid),pid,expected,"PENDING")
            @firestore.transactional
            def bind(tx):
                actual=current(tx)
                saved=doc.get(transaction=tx).to_dict() or {}
                indices=[ref(client,c,pid) for c in ("hosted_panel_sandbox_payment_ids","private_asaas_panel_payment_ids","private_asaas_mac_payment_ids","private_asaas_sandbox_bindings")]
                if actual!=expected or saved!={**expected,"payment_id":pid,"status":"created_unbound"} or any(i.get(transaction=tx).exists for i in indices):
                    raise ReconciliationError("Binding conflict")
                tx.create(indices[0],{"offer_id":offer_id})
                tx.update(doc,{"status":"bound"})
            bind(client.transaction())
        except Exception:
            raise ReconciliationError("Charge outcome uncertain; reconcile same offer") from None
    @firestore.transactional
    def read(tx):
        expected=current(tx)
        saved=doc.get(transaction=tx).to_dict() or {}
        pid=saved.get("payment_id")
        if saved.get("status")!="bound" or any(saved.get(k)!=v for k,v in expected.items()) or not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid):
            raise ReconciliationError("Charge unavailable")
        if (ref(client,"hosted_panel_sandbox_payment_ids",pid).get(transaction=tx).to_dict() or {}).get("offer_id")!=offer_id:
            raise ReconciliationError("Binding conflict")
        return saved
    binding=read(client.transaction())
    pid=binding["payment_id"]
    payment=retrieve_payment(pid)
    result={"offer_id":offer_id,"environment":"sandbox","amount_cents":binding["amount_cents"],
            "payment_enabled":False,"access_granted":False,"wallet_credited":False}
    if payment.get("status")=="PENDING":
        match_payment(payment,pid,binding,"PENDING")
        qr=_retrieve_qr(key,pid,binding["amount_cents"])
        result.update(status="pending_sandbox",**{k:qr[k] for k in ("encodedImage","payload","expirationDate")})
    elif payment.get("status")=="RECEIVED":
        result.update(status="received_sandbox",**verified_net_cents(payment,pid,binding))
    else:
        raise ReconciliationError("Payment unavailable")
    @firestore.transactional
    def store(tx):
        expected=current(tx)
        saved=doc.get(transaction=tx).to_dict() or {}
        old=receipt.get(transaction=tx).to_dict()
        index=ref(client,"hosted_panel_sandbox_payment_ids",pid).get(transaction=tx).to_dict() or {}
        if saved!=binding or any(saved.get(k)!=v for k,v in expected.items()) or index.get("offer_id")!=offer_id:
            raise ReconciliationError("Binding changed")
        if result["status"]=="received_sandbox":
            evidence={**result,"payment_id":pid,"seller_id":binding["seller_id"]}
            if old is not None and any(old.get(k)!=v for k,v in evidence.items()):
                raise ReconciliationError("Receipt conflict")
            if old is None: tx.create(receipt,{**evidence,"verified_at":int(time.time())})
        elif old is not None:
            raise ReconciliationError("Payment status changed")
        tx.set(view,{**result,"updated_at":int(time.time())})
    store(client.transaction())
    return {k:v for k,v in result.items() if k not in ("encodedImage","payload")}

def public_view(client,offer):
    config(client)
    if offer.get("preview_only") is not True: return None
    row=ref(client,"hosted_panel_sandbox_views",offer["offer_id"]).get().to_dict() or {}
    if row.get("offer_id")!=offer["offer_id"] or row.get("amount_cents")!=offer["price_cents"] or row.get("environment")!="sandbox" or row.get("payment_enabled") is not False or row.get("access_granted") is not False or row.get("wallet_credited") is not False:
        return None
    if row.get("status")=="pending_sandbox":
        if type(row.get("updated_at")) is not int or time.time()-row["updated_at"]>600: return None
        fields=("encodedImage","payload","expirationDate")
    elif row.get("status")=="received_sandbox":
        fields=("gross_cents","net_cents","provider_fee_cents")
    else: return None
    return {k:row[k] for k in ("status","amount_cents","environment",*fields)}
