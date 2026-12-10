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

def operate(client,token,offer_id,action,*,buyer_request_id=None):
    key,customer=config(client)
    if not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id) or action not in ("prepare","refresh"):
        raise ValueError("Invalid request")
    doc=ref(client,"hosted_panel_sandbox_bindings",offer_id)
    view=ref(client,"hosted_panel_sandbox_views",offer_id)
    receipt=ref(client,"hosted_panel_sandbox_receipts",offer_id)
    limit=ref(client,"private_integrations","hosted_panel_sandbox_rate")
    buyer_hash=None
    if buyer_request_id is not None:
        from firestore_auth import digest
        if (token is not None or os.getenv("IVEPLAY_HOSTED_BUYER_PIX_ENABLED")!="yes"
                or not isinstance(buyer_request_id,str) or not re.fullmatch(r"[a-f0-9]{64}",buyer_request_id)):
            raise AuthError("Buyer Sandbox PIX disabled")
        buyer_hash=digest("hosted-panel-buyer:"+offer_id+":"+buyer_request_id)
    def current(tx):
        now=int(time.time())
        row=ref(client,"hosted_panel_offer_previews",offer_id).get(transaction=tx).to_dict() or {}
        if buyer_hash is None:
            ident,actor=session_actor(client,tx,token,now)
        else:
            from firestore_auth import account_chain
            from firestore_permissions import can_create_panel
            ident=row.get("seller_id")
            if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",ident):
                raise AuthError("Offer unavailable")
            actor=account_chain(client,tx,ident,now)[ident]
            registration=ref(client,"hosted_panel_sandbox_buyers",offer_id).get(transaction=tx).to_dict() or {}
            if (registration.get("request_hash")!=buyer_hash or registration.get("environment")!="sandbox"
                    or registration.get("offer_id")!=offer_id or registration.get("seller_id")!=ident
                    or registration.get("amount_cents")!=row.get("price_cents")
                    or any(registration.get(k)!=row.get(k) for k in ("role","mode","days"))
                    or registration.get("status") not in ("awaiting_payment_sandbox","registered_demo_only")
                    or type(registration.get("expires_at")) is not int or registration["expires_at"]<=now
                    or not can_create_panel(actor["role"],row.get("role"))):
                raise AuthError("Buyer reservation unavailable")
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

def buyer_demo(client, offer_id, request_id, action, *, password=None):
    """Single-buyer reservation before PIX creation; only synthetic data, never login access."""
    from firestore_auth import digest, account_chain
    from firestore_permissions import can_create_panel
    config(client)
    if (not isinstance(offer_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32}",offer_id)
            or not isinstance(request_id,str) or not re.fullmatch(r"[a-f0-9]{64}",request_id)
            or action not in ("stage","status","activate-demo")):
        raise ValueError("Invalid buyer request")
    activate=action=="activate-demo"
    if activate:
        from werkzeug.security import generate_password_hash, check_password_hash
        from firestore_auth import require_password, username_key
        if os.getenv("IVEPLAY_HOSTED_BUYER_LOGIN_ENABLED")!="yes":
            raise AuthError("Demo login disabled")
        require_password(password,12)
        password_hash=generate_password_hash(password)
    elif password is not None:
        raise ValueError("Unexpected password")
    identity=digest("hosted-panel-buyer:"+offer_id+":"+request_id)
    offer_ref=ref(client,"hosted_panel_offer_previews",offer_id)
    registration_ref=ref(client,"hosted_panel_sandbox_buyers",offer_id)
    binding_ref=ref(client,"hosted_panel_sandbox_bindings",offer_id)
    receipt_ref=ref(client,"hosted_panel_sandbox_receipts",offer_id)
    demo_ref=ref(client,"hosted_panel_sandbox_demo_accounts",identity)
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        offer=offer_ref.get(transaction=tx).to_dict() or {}
        if (offer.get("active") is not True or offer.get("role") not in ("chef_master","ultra_master","master_revenda")
                or type(offer.get("price_cents")) is not int or not 500<=offer["price_cents"]<=10000):
            raise AuthError("Offer unavailable")
        seller=offer["seller_id"]
        actor=account_chain(client,tx,seller,now)[seller]
        if actor.get("role")!="super_admin" or not can_create_panel(actor["role"],offer["role"]):
            raise AuthError("Founder-owned test offer required")
        mode,days=offer.get("mode"),offer.get("days")
        if not ((mode=="monthly" and type(days) is int and 1<=days<=31) or (mode=="credits" and days is None)):
            raise AuthError("Invalid plan")
        expected={"offer_id":offer_id,"seller_id":seller,"role":offer["role"],"mode":mode,"days":days,
                  "amount_cents":offer["price_cents"],"environment":"sandbox"}
        row=registration_ref.get(transaction=tx).to_dict()
        binding=binding_ref.get(transaction=tx).to_dict() or {}
        receipt=receipt_ref.get(transaction=tx).to_dict() or {}
        demo=demo_ref.get(transaction=tx).to_dict()
        base={"offer_id":offer_id,"environment":"sandbox","payment_enabled":False,
              "access_granted":False,"wallet_credited":False,"amount_cents":expected["amount_cents"],
              "role":expected["role"]}
        if row is None:
            if action!="stage" or binding or receipt or demo:
                raise AuthError("Registration must precede payment")
            tx.create(registration_ref,{**expected,"request_hash":identity,"created_at":now,
                       "expires_at":now+172800,"status":"awaiting_payment_sandbox",
                       "username":"demo_"+identity[:24],"email":identity[:24]+"@example.invalid"})
            return {**base,"status":"awaiting_payment_sandbox","demo_created":False}
        if (row.get("request_hash")!=identity or any(row.get(k)!=v for k,v in expected.items())
                or type(row.get("expires_at")) is not int or row["expires_at"]<=now):
            raise AuthError("Registration unavailable")
        if not receipt:
            if demo or row.get("status")!="awaiting_payment_sandbox":
                raise AuthError("Registration conflict")
            return {**base,"status":"awaiting_payment_sandbox","demo_created":False}
        pid=binding.get("payment_id")
        if (not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)
                or binding.get("status")!="bound" or binding.get("billing_type")!="PIX"
                or binding.get("external_reference")!="iveplay-hosted-panel-"+offer_id
                or any(binding.get(k)!=v for k,v in expected.items())
                or (ref(client,"hosted_panel_sandbox_payment_ids",pid).get(transaction=tx).to_dict() or {}).get("offer_id")!=offer_id):
            raise AuthError("Payment binding unavailable")
        gross,net,fee=(receipt.get(k) for k in ("gross_cents","net_cents","provider_fee_cents"))
        if (receipt.get("status")!="received_sandbox" or receipt.get("environment")!="sandbox"
                or receipt.get("payment_id")!=pid or receipt.get("seller_id")!=seller
                or receipt.get("offer_id")!=offer_id or receipt.get("amount_cents")!=expected["amount_cents"]
                or receipt.get("payment_enabled") is not False or receipt.get("access_granted") is not False
                or receipt.get("wallet_credited") is not False
                or any(type(v) is not int or v<0 for v in (gross,net,fee))
                or gross!=expected["amount_cents"] or net+fee!=gross
                or type(receipt.get("verified_at")) is not int
                or not row["created_at"]<=receipt["verified_at"]<=now):
            raise AuthError("Verified payment required")
        account={**expected,"request_hash":identity,"username":row["username"],"email":row["email"],
                 "status":"registered_demo_only","payment_id":pid,"gross_cents":gross,
                 "net_cents":net,"provider_fee_cents":fee,"access_granted":False,"wallet_credited":False}
        login=None
        if activate:
            if demo is None or row.get("status")!="registered_demo_only":
                raise AuthError("Complete verified registration first")
            account_id=digest("hosted-panel-test-login:"+identity)[:32]
            account_ref=ref(client,"accounts",account_id)
            username_ref=ref(client,"usernames",username_key(row["username"]))
            email_ref=ref(client,"account_emails",digest(row["email"]))
            wallet_ref=ref(client,"credit_wallets",account_id)
            existing=account_ref.get(transaction=tx).to_dict()
            username_index=username_ref.get(transaction=tx).to_dict()
            email_index=email_ref.get(transaction=tx).to_dict()
            wallet=wallet_ref.get(transaction=tx).to_dict()
            expiry=min(now+86400,row["expires_at"])
            if mode=="monthly":
                expiry=min(expiry,now+days*86400)
            if existing is not None:
                if (existing.get("source")!="hosted_panel_sandbox_login" or existing.get("demo_identity")!=identity
                        or existing.get("parent_id")!=seller or existing.get("role")!=expected["role"]
                        or existing.get("status")!="active" or existing.get("expires_at",0)<=now
                        or existing.get("username")!=row["username"] or not check_password_hash(existing["password_hash"],password)
                        or username_index!={"account_id":account_id} or email_index!={"account_id":account_id}
                        or not wallet or wallet.get("account_id")!=account_id):
                    raise AuthError("Demo login unavailable")
            else:
                if username_index is not None or email_index is not None or wallet is not None:
                    raise AuthError("Demo login conflict")
                tx.create(account_ref,{"id":account_id,"parent_id":seller,"role":expected["role"],"mode":mode,
                    "username":row["username"],"email":row["email"],"full_name":"Comprador de Teste Sandbox",
                    "password_hash":password_hash,"status":"active","email_verified":False,
                    "expires_at":expiry,"created_at":now,"source":"hosted_panel_sandbox_login","demo_identity":identity})
                tx.create(username_ref,{"account_id":account_id})
                tx.create(email_ref,{"account_id":account_id})
                tx.create(wallet_ref,{"account_id":account_id,"balance":0,"unlimited_until":expiry if mode=="monthly" else None})
                tx.create(ref(client,"audit_events",digest("hosted-panel-demo-login:"+identity)),
                    {"actor_id":seller,"target_id":account_id,"action":"panel.sandbox_login_created","created_at":now})
            login={"demo_login_enabled":True,"username":row["username"]}
        if demo is None:
            if row.get("status")!="awaiting_payment_sandbox":
                raise AuthError("Registration conflict")
            tx.create(demo_ref,{**account,"created_at":now})
            tx.update(registration_ref,{"status":"registered_demo_only","completed_at":now})
        elif row.get("status")!="registered_demo_only" or any(demo.get(k)!=v for k,v in account.items()):
            raise AuthError("Registration conflict")
        return {**base,"status":"registered_demo_only","demo_created":True,
                "gross_cents":gross,"net_cents":net,"provider_fee_cents":fee,**(login or {})}
    return apply(client.transaction())
