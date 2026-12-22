"""Mercado Pago Checkout Pro pilot. Disposable Firestore and test users only."""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import time
import urllib.request
from uuid import UUID
from decimal import Decimal
from urllib.parse import urlencode
from cryptography.fernet import Fernet


def check(condition):
    if not condition:
        raise ValueError("Mercado Pago verification failed")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


TEST_ID = r"ORDTST[A-Z0-9]{26}"


def money(value):
    check(isinstance(value, str) and re.fullmatch(r"[0-9]{1,12}(?:[.][0-9]{1,2})?", value))
    return int(Decimal(value) * 100)


def send(path, body=None, token=None):
    check((path == "/oauth/token" and body and body.get("test_token") is True)
          or (path == "/v1/orders" and body and token)
          or (body is None and token and re.fullmatch("/v1/orders/" + TEST_ID, path)))
    headers={"Content-Type":"application/json","Accept":"application/json"}
    if path == "/v1/orders":
        headers["X-Idempotency-Key"] = str(UUID(body["external_reference"][:32], version=4))
    if token:
        headers["Authorization"]="Bearer "+token
    req=urllib.request.Request("https://api.mercadopago.com"+path,
        None if body is None else json.dumps(body).encode(),headers)
    try:
        with urllib.request.build_opener(NoRedirect()).open(req,timeout=9) as resp:
            raw=resp.read(262145)
            check(len(raw)<=262144 and resp.status in (200,201))
            return json.loads(raw,parse_float=Decimal)
    except Exception:
        raise RuntimeError("Provider unavailable") from None


def signed(secret,signature,rid,pid,now):
    check(re.fullmatch(TEST_ID,pid) and re.fullmatch(r"[A-Za-z0-9_-]{1,128}",rid))
    parts=[x.strip().split("=",1) for x in signature.split(",")]
    check(len(parts)==2 and all(len(x)==2 for x in parts))
    fields=dict(parts)
    ts=fields.get("ts","")
    check(re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?",ts))
    check(abs(now-int(ts[:10]))<=300)
    template=f"id:{pid.lower()};request-id:{rid};ts:{ts};"
    expected=hmac.digest(secret.encode(),template.encode(),"sha256").hex()
    check(hmac.compare_digest(expected,fields.get("v1","")))


class Pilot:
    def __init__(self,db,env,transport=send):
        check(db.project.startswith("demo-") and os.getenv("FIRESTORE_EMULATOR_HOST")
              and env.get("IVEPLAY_MP_MODE")=="sandbox")
        self.db,self.send=db,transport
        self.base=env["IVEPLAY_MP_ORIGIN"]
        check(re.fullmatch(r"https://[a-z0-9.-]+",self.base))
        self.buyer = env.get("IVEPLAY_MP_TEST_BUYER_EMAIL", "")
        self.client=env["IVEPLAY_MP_CLIENT_ID"]
        self.secret=env["IVEPLAY_MP_CLIENT_SECRET"]
        self.hook=env["IVEPLAY_MP_WEBHOOK_SECRET"]
        self.founder=env["IVEPLAY_MP_FOUNDER_USER_ID"]
        self.test_seller = env.get("IVEPLAY_MP_TEST_SELLER_ID", "")
        check(re.fullmatch(r"[1-9][0-9]{0,24}", self.test_seller) and self.test_seller != self.founder)
        check(self.client.isdigit() and self.founder.isdigit() and self.secret and len(self.hook)>=16)
        self.box=Fernet(env["IVEPLAY_MP_ENCRYPTION_KEY"].encode())
        self.callback=self.base+"/api/mp/callback"

    def ref(self,collection,key):
        check(re.fullmatch(r"[A-Za-z0-9_-]{1,128}",key))
        return self.db.collection(collection).document(key)

    def read(self,c,k,tx=None):
        return self.ref(c,k).get(transaction=tx).to_dict() or {}

    def run(self,fn):
        from google.cloud import firestore
        return firestore.transactional(fn)(self.db.transaction())

    def seller(self,tx,session):
        from firestore_auth import session_actor
        ident,actor=session_actor(self.db,tx,session,int(time.time()))
        check(actor["role"] in ("chef_master","ultra_master","master_revenda")
              and not actor.get("source"))
        return ident

    def begin(self,session):
        sid=self.run(lambda tx:self.seller(tx,session))
        state,cookie,verifier=[secrets.token_urlsafe(32) for _ in range(3)]
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        self.ref("mp_states",digest(state)).create(dict(seller=sid,cookie=digest(cookie),
            proof=self.box.encrypt(json.dumps([session,verifier]).encode()).decode(),
            expires=int(time.time())+600))
        return "https://auth.mercadopago.com/authorization?"+urlencode(dict(
            client_id=self.client,redirect_uri=self.callback,response_type="code",platform_id="mp",
            state=state,code_challenge=challenge,code_challenge_method="S256")),cookie

    def exchange(self,**fields):
        result=self.send("/oauth/token",dict(client_id=self.client,client_secret=self.secret,
                         test_token=True,**fields))
        uid=str(result["user_id"])
        check(re.fullmatch(r"[0-9]{1,25}",uid) and uid==self.test_seller and result["access_token"]
              and result.get("live_mode", False) is False and int(result["expires_in"])>120)
        return uid,result

    def pack(self,sid,uid,result):
        return dict(uid=uid,expires=int(time.time())+int(result["expires_in"]),
            sealed=self.box.encrypt(json.dumps([sid,uid,result["access_token"],
                result.get("refresh_token") if "offline_access" in result.get("scope","").split() else None]).encode()).decode())

    def connect(self,state,cookie,code):
        check(re.fullmatch(r"[A-Za-z0-9_-]{43}",state) and cookie and code and len(code)<1024)
        def consume(tx):
            key=digest(state)
            row=self.read("mp_states",key,tx)
            check(row and row["expires"]>time.time() and hmac.compare_digest(row["cookie"],digest(cookie)))
            session,verifier=json.loads(self.box.decrypt(row["proof"].encode(),ttl=600))
            check(self.seller(tx,session)==row["seller"])
            tx.delete(self.ref("mp_states",key))
            return row["seller"],session,verifier
        sid,session,verifier=self.run(consume)
        uid,result=self.exchange(grant_type="authorization_code",code=code,redirect_uri=self.callback,
                                 code_verifier=verifier)
        packed=self.pack(sid,uid,result)
        def save(tx):
            check(self.seller(tx,session)==sid)
            check(self.read("mp_owners",uid,tx).get("seller",sid)==sid)
            check(self.read("mp_connections",sid,tx).get("uid",uid)==uid)
            tx.set(self.ref("mp_connections",sid),packed)
            tx.set(self.ref("mp_owners",uid),{"seller":sid})
        self.run(save)

    def token(self,sid,uid):
        row=self.read("mp_connections",sid)
        check(row.get("uid")==uid and self.read("mp_owners",uid).get("seller")==sid)
        owner,user,access,refresh=json.loads(self.box.decrypt(row["sealed"].encode()))
        check((owner,user)==(sid,uid) and uid==self.test_seller)
        if row["expires"]>time.time()+90:
            return access
        check(refresh)
        def claim(tx):
            cur=self.read("mp_connections",sid,tx)
            check(cur==row and not cur.get("refreshing"))
            tx.update(self.ref("mp_connections",sid),{"refreshing":True})
        self.run(claim)
        new,result=self.exchange(grant_type="refresh_token",refresh_token=refresh)
        check(new==uid)
        def save(tx):
            check(self.read("mp_connections",sid,tx)==dict(row,refreshing=True))
            tx.set(self.ref("mp_connections",sid),self.pack(sid,uid,result))
        self.run(save)
        return result["access_token"]

    def validate(self,tx,oid,order,now):
        from firestore_devices import _activation_quote_in_transaction
        from firestore_auth import account_chain
        from firestore_permissions import has_intrinsic_unlimited_credits
        sid,ident=order["seller_id"],order["installation_id"]
        check(order["expires_at"]>now and not order["access_granted"] and
              self.read("activation_order_pending",ident,tx).get("order_id")==oid)
        row=self.read("installations",ident,tx)
        check(row["owner_id"]==sid and row["key_hash"]==order["key_hash"] and
              row.get("expires_at")==order.get("license_expires_at"))
        quote=_activation_quote_in_transaction(self.db,tx,row,now,order["plan_months"])
        check(all(quote[k]==order[k] for k in ("mac","app","amount_cents","duration_days","currency","operation")))
        actor=account_chain(self.db,tx,sid,now)[sid]
        check(actor["role"] in ("chef_master","ultra_master","master_revenda") and not actor.get("source"))
        uid=self.read("mp_connections",sid,tx)["uid"]
        check(uid==self.test_seller and self.read("mp_owners",uid,tx).get("seller")==sid)
        w=self.read("credit_wallets",sid,tx)
        unlimited=(has_intrinsic_unlimited_credits(actor["role"]) or (w.get("unlimited_until") or 0)>now
                   or (actor.get("mode")=="monthly" and (actor.get("expires_at") or 0)>now))
        if not unlimited:
            check(type(w.get("balance")) is int and w["balance"]>0)
        return uid,None if unlimited else w["balance"]

    def checkout(self,ticket,months):
        check(re.fullmatch(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9.-]{1,185}", self.buyer))
        from firestore_devices import redeem_activation_portal_ticket
        q=redeem_activation_portal_ticket(self.db,ticket,stage_order=True,plan_months=months)
        oid=q["order_id"]
        def reserve(tx):
            order=self.read("activation_checkout_orders",oid,tx)
            check(order["status"]=="staged")
            uid,_=self.validate(tx,oid,order,int(time.time()))
            tx.update(self.ref("activation_checkout_orders",oid),dict(status="mp_preparing",merchant=uid))
            return order,uid
        order,uid=self.run(reserve)
        token=self.token(order["seller_id"],uid)
        check(order["currency"] == "BRL" and order["amount_cents"] > 0)
        amount = format(Decimal(order["amount_cents"]) / 100, ".2f")
        ttl = order["expires_at"] - int(time.time())
        check(ttl > 0)
        created = self.send("/v1/orders", dict(
            type="online", processing_mode="manual", external_reference=oid,
            payer={"email": self.buyer}, total_amount=amount, expiration_time=f"PT{ttl}S",
            items=[dict(title=f"IVEPLAY {q['app']} · {months} meses", quantity=1, unit_price=amount)]
        ), token)
        pid = created["id"]
        check(re.fullmatch(TEST_ID, pid) and created["status"] == "created"
              and created.get("live_mode", False) is False and str(created["user_id"]) == uid
              and created["external_reference"] == oid and created["currency"] == "BRL"
              and money(created["total_amount"]) == order["amount_cents"])
        url = created["checkout_url"]
        check(re.fullmatch(r"https://www[.]mercadopago[.]com[.]br/checkout/v1/redirect[?]order_id="
                           + pid + r"(?:&pref_id=[A-Za-z0-9_-]{1,180})?",url))
        self.ref("activation_checkout_orders",oid).update(dict(status="mp_pending", mp_order=pid))
        return url

    def notify(self,signature,rid,pid,body):
        pid = pid.upper()
        signed(self.hook,signature,rid,pid,int(time.time()))
        check(body["type"] == "order" and body["data"]["id"] == pid and body["live_mode"] is False
              and str(body["application_id"]) == self.client)
        uid = str(body["user_id"])
        sid = self.read("mp_owners",uid)["seller"]
        payment = self.send("/v1/orders/" + pid, None, self.token(sid,uid))
        check(payment["id"] == pid and payment.get("live_mode", False) is False
              and str(payment["user_id"]) == uid and payment["type"] == "online")
        if payment["status"] != "processed":
            return False
        oid = payment["external_reference"]
        check(re.fullmatch(r"[0-9a-f]{64}",oid) and payment["currency"] == "BRL"
              and payment["status_detail"] == "accredited" and not payment.get("refunds"))
        amount = money(payment["total_amount"])
        check(amount > 0 and money(payment["total_paid_amount"]) == amount
              and money(payment.get("refunded_amount", "0")) == 0)
        def grant(tx):
            old=self.read("mp_receipts",pid,tx)
            order=self.read("activation_checkout_orders",oid,tx)
            check(order["seller_id"]==sid and order["merchant"]==uid and order["mp_order"]==pid and amount==order["amount_cents"])
            if old:
                check(old["order"]==oid and order["status"]=="mp_paid")
                return False
            check(order["status"]=="mp_pending")
            now=int(time.time())
            merchant,credits=self.validate(tx,oid,order,now)
            check(merchant==uid)
            end=max(now,order.get("license_expires_at") or 0)+order["duration_days"]*86400
            if credits is not None:
                tx.update(self.ref("credit_wallets",sid),dict(balance=credits-1))
            tx.update(self.ref("installations",order["installation_id"]),dict(license_kind="paid",expires_at=end))
            tx.update(self.ref("activation_checkout_orders",oid),dict(status="mp_paid",access_granted=True))
            tx.delete(self.ref("activation_order_pending",order["installation_id"]))
            tx.create(self.ref("mp_receipts",pid),dict(order=oid,created_at=now,seller=sid,credit_used=credits is not None))
            return True
        return self.run(grant)


def mount(app,db,session):
    from flask import request, jsonify, redirect
    from firestore_devices import issue_activation_portal_ticket
    pilot=Pilot(db,os.environ)

    @app.get("/api/mp/status")
    def status_mp():
        def read(tx):
            sid=pilot.seller(tx,session())
            info=pilot.read("mp_connections",sid,tx)
            return dict(connected=bool(info and not info.get("refreshing")
                        and info["expires"]>time.time()+90))
        return jsonify(pilot.run(read))

    @app.post("/api/mp/connect")
    def start_mp():
        check(request.headers.get("Origin")==pilot.base and request.is_json)
        url,cookie=pilot.begin(session())
        response=jsonify(url=url)
        response.set_cookie("__Host-mp",cookie,secure=True,httponly=True,samesite="Lax",path="/",max_age=600)
        return response

    @app.get("/api/mp/callback")
    def finish_mp():
        try:
            pilot.connect(request.args["state"],request.cookies.get("__Host-mp"),request.args["code"])
            response=redirect("/admin?mp=connected",303)
        except Exception:
            response=redirect("/admin?mp=retry",303)
        response.delete_cookie("__Host-mp",secure=True,httponly=True,samesite="Lax",path="/")
        return response

    @app.post("/api/device/<ident>/activation-ticket")
    def mp_ticket(ident):
        return jsonify(issue_activation_portal_ticket(db,ident,session()))

    @app.get("/activation-checkout")
    def mp_page():
        response=app.send_static_file("mp-checkout.html")
        response.headers["Cache-Control"]="no-store"
        return response

    @app.post("/api/mp/checkout")
    def open_mp():
        check(request.headers.get("Origin")==pilot.base)
        data=request.get_json()
        check(set(data)=={"ticket","months"})
        try:
            return jsonify(url=pilot.checkout(data["ticket"],data["months"]))
        except Exception:
            return jsonify(error="Checkout unavailable"),409

    @app.post("/api/mp/webhook")
    def payment_mp():
        try:
            check(len(request.args.getlist("data.id"))==1)
            pilot.notify(request.headers.get("x-signature",""),request.headers.get("x-request-id",""),
                         request.args["data.id"],request.get_json())
            return "",200
        except Exception:
            return "",503
