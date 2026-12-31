"""Seller-controlled Mercado Pago connection. OAuth material never enters the panel API."""
import base64
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import closing
from functools import partial
from urllib.parse import urlencode
from urllib.request import Request, ProxyHandler, build_opener
from cryptography.fernet import Fernet
from flask import jsonify, request, Response
from google.cloud import firestore
import firestore_auth as auth
import mp_orders as mp
from mp_orders import require
from commercial_resellers import owner_valid, roots
from founder_sale_inbox import panel_binding

CALLBACK = "https://iveplay-painel-homologacao.onrender.com/oauth/mercadopago/callback"
BASE = "/api/wallet/mercadopago"
COOKIE = "__Host-iveplay-mp"
TTL = 600


def configured():
    return bool(re.fullmatch(r"[1-9][0-9]{3,22}", os.getenv("MP_CLIENT_ID",""))
                and len(os.getenv("MP_CLIENT_SECRET","")) >= 16
                and re.fullmatch(r"[A-Za-z0-9_-]{43}=",os.getenv("MP_WALLET_KEY","")))


def vault():
    return Fernet(os.environ["MP_WALLET_KEY"].encode())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def ref(db, owner):
    return db.collection("mp_seller_links").document(owner)


def reverse(db, uid):
    return db.collection("mp_link_owners").document(uid)


def read(doc,tx=None):
    return doc.get(transaction=tx).to_dict() or {}


def run(db,fn):
    return firestore.transactional(fn)(db.transaction())


def commercial():
    from mac_commercial_client import create_commercial_client
    return create_commercial_client()


def validate_uid(uid):
    require(isinstance(uid,str) and re.fullmatch(r"[1-9][0-9]{0,19}",uid)
            and os.getenv("MP_PRODUCTION_SELLER_ID") and uid != os.getenv("MP_PRODUCTION_SELLER_ID")
            and not any(k.startswith("MP_AUTHORIZED_SELLER_") and v==uid for k,v in os.environ.items()))


def credentials(db,owner,tx=None):
    row = read(ref(db,owner),tx)
    uid = row.get("uid")
    validate_uid(uid)
    require(row.get("owner")==owner and row["expires"]>time.time()
            and read(reverse(db,uid),tx)=={"owner":owner})
    data = json.loads(vault().decrypt(row["secret"].encode()))
    require(data["owner"]==owner and data["uid"]==uid and data["token"].startswith("APP_USR-"))
    return uid,data["token"]


def start(db,owner,session,now):
    require(configured() and owner!=roots()[1])
    state=secrets.token_urlsafe(32)
    browser=secrets.token_urlsafe(32)
    verifier=secrets.token_urlsafe(48)
    challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    def save(tx):
        doc=ref(db,owner)
        row=read(doc,tx)
        require(not row.get("uid") or row["expires"]<=now)
        # Only the most recent authorization attempt can be completed.
        tx.set(doc,dict(state=digest(state),session=digest(session),started=now,pending=None,claim=None),merge=True)
    run(db,save)
    proof=vault().encrypt(json.dumps([owner,state,browser,verifier]).encode()).decode()
    url="https://auth.mercadopago.com/authorization?"+urlencode(dict(
        client_id=os.environ["MP_CLIENT_ID"],response_type="code",platform_id="mp",
        state=state,redirect_uri=CALLBACK,code_challenge=challenge,code_challenge_method="S256"))
    return url,proof


def exchange(code,verifier):
    payload=dict(client_id=os.environ["MP_CLIENT_ID"],client_secret=os.environ["MP_CLIENT_SECRET"],
                 grant_type="authorization_code",code=code,redirect_uri=CALLBACK,code_verifier=verifier)
    req=Request("https://api.mercadopago.com/oauth/token",data=json.dumps(payload).encode(),
                headers={"Content-Type":"application/json","Accept":"application/json"})
    with build_opener(ProxyHandler({}),mp.NoRedirect()).open(req,timeout=10) as res:
        require(res.status==200 and res.headers.get_content_type()=="application/json")
        data=json.loads(res.read(65536))
    uid=str(data.get("user_id",""))
    validate_uid(uid)
    token=data.get("access_token","")
    ttl=data.get("expires_in")
    require(data.get("live_mode") is True and token.startswith("APP_USR-")
            and type(ttl) is int and 60 < ttl <= 366*86400)
    mp.verify_account(uid,partial(mp.api,delegated=token))
    return uid,token,ttl


def callback(db,proof,state,code,now):
    require(configured() and re.fullmatch(r"[A-Za-z0-9_-]{43}",state)
            and re.fullmatch(r"[A-Za-z0-9._-]{6,1024}",code))
    owner,expected,_,verifier=json.loads(vault().decrypt(proof.encode(),ttl=TTL))
    require(secrets.compare_digest(expected,state) and owner!=roots()[1] and owner_valid(db,owner))
    doc=ref(db,owner)
    def claim(tx):
        row=read(doc,tx)
        require(row.get("state")==digest(state) and now < row["started"]+TTL)
        tx.update(doc,{"state":None,"claim":digest(state)})
    run(db,claim)
    uid,token,ttl=exchange(code,verifier)
    encrypted=vault().encrypt(json.dumps(dict(owner=owner,uid=uid,token=token)).encode()).decode()
    def stage(tx):
        row=read(doc,tx)
        require(row.get("claim")==digest(state) and not row.get("state")
                and now<row["started"]+TTL and row.get("uid",uid)==uid
                and read(reverse(db,uid),tx) in ({},{"owner":owner}))
        tx.update(doc,dict(claim=None,pending=dict(uid=uid,secret=encrypted,expires=now+ttl-30)))
    run(db,stage)


def change(db,owner,session,action,now):
    require(owner!=roots()[1])
    doc=ref(db,owner)
    def apply(tx):
        row=read(doc,tx)
        if action=="disconnect":
            uid=row.get("uid")
            require(uid and row["owner"]==owner and read(reverse(db,uid),tx)=={"owner":owner})
            require(not list(db.collection("mp_mac_orders").where("binding.seller_id","==",owner)
                             .where("status","in",["reserved","bound"]).limit(1).stream(transaction=tx)))
            tx.delete(reverse(db,uid))
            tx.delete(doc)
            return
        require(action=="confirm" and row.get("session")==digest(session) and now<row["started"]+TTL)
        pending=row["pending"]
        uid=pending["uid"]
        validate_uid(uid)
        require(pending["expires"]>now and row.get("uid",uid)==uid
                and read(reverse(db,uid),tx) in ({},{"owner":owner}))
        tx.set(reverse(db,uid),{"owner":owner})
        tx.set(doc,dict(pending,owner=owner,linked=now))
    run(db,apply)


def status(db,owner,session,now):
    if owner==roots()[1]:
        uid=os.getenv("MP_PRODUCTION_SELLER_ID","")
        return dict(kind="founder",suffix=uid[-4:],connected=bool(uid and os.getenv("MP_PRODUCTION_ACCESS_TOKEN")),
                    sales=mp_enabled(),available=False)
    row=read(ref(db,owner))
    current=row.get("uid","")
    pending=row.get("pending") if row.get("session")==digest(session) and now<row["started"]+TTL else None
    connected=bool(current and row["expires"]>now and row.get("owner")==owner
                   and read(reverse(db,current))=={"owner":owner})
    return dict(kind="seller",connected=connected,suffix=current[-4:],available=configured(),
                pending=pending["uid"][-4:] if pending else "",
                sales=connected and mp_enabled() and os.getenv("IVEPLAY_MP_RESELLER_CHECKOUT")=="yes")


def mp_enabled():
    from mp_activation import enabled
    return enabled(os.environ)


def prepare_missing(private,db,owner,session,commit):
    """Only the signed-in seller with a verified hierarchy may initialize an empty commercial identity."""
    from commercial_resellers import plan
    from founder_sale_inbox import pinned
    from mac_commercial_preflight import verify_commercial_configuration
    panel,root=roots()
    require(panel and root and owner!=root and owner_valid(db,root))
    project,database=verify_commercial_configuration(os.environ,db)
    def source(tx):
        now=int(time.time())
        ident,actor=auth.session_actor(private,tx,session,now)
        require(actor.get("email_verified") is not False
                and panel_binding(private,tx,ident,actor)==owner)
        credits=auth.ref(private,"credit_wallets",ident).get(transaction=tx).to_dict() or {}
        key,records=plan(ident,actor,credits,now,private=private,tx=tx)
        require(key==owner)
        return records
    records=run(private,source)
    def apply(tx):
        marker=auth.ref(db,"system","commercial_guard").get(transaction=tx).to_dict()
        require(marker==dict(purpose="iveplay-commercial",project=project,database=database,
                             synthetic_data_only=False)
                and not auth.ref(db,"system","homologation_guard").get(transaction=tx).exists
                and pinned(db,root,tx))
        founder=read(auth.ref(db,"accounts",root),tx)
        require(founder.get("id")==root and founder.get("role")=="super_admin"
                and founder.get("source")=="commercial_bootstrap_v1"
                and founder.get("status")=="active" and founder.get("parent_id") is None
                and founder.get("expires_at") is None)
        docs={name:auth.ref(db,name,owner) for name in records}
        if any(doc.get(transaction=tx).exists for doc in [*docs.values(),ref(db,owner)]):
            return False
        if commit:
            require(configured())
            for name,doc in docs.items():
                tx.create(doc,records[name])
        return True
    return run(db,apply)


def register(app,private):
    @app.route(BASE,methods=["GET","POST"])
    def mp_seller_wallet_api():
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer "):
            raise auth.AuthError("Session required")
        session=header[7:]
        now=int(time.time())
        def who(tx):
            ident,actor=auth.session_actor(private,tx,session,now)
            return panel_binding(private,tx,ident,actor)
        owner=run(private,who)
        if not owner:
            return jsonify(error="unlinked_panel"),403
        stage="commercial"
        try:
            payload=request.get_json(silent=True) if request.method=="POST" else None
            if request.method=="POST":
                require(isinstance(payload,dict) and set(payload)=={"action"})
            action=payload["action"] if payload else None
            with closing(commercial()) as db:
                stage="owner"
                if not owner_valid(db,owner):
                    require(owner!=roots()[1] and (request.method=="GET" or action=="connect"))
                    stage="registration"
                    if not prepare_missing(private,db,owner,session,request.method=="POST"):
                        app.logger.warning("mp_wallet registration_conflict")
                        return jsonify(error="registration_conflict"),409
                    if request.method=="GET":
                        return jsonify(kind="seller",available=configured(),connected=False,
                                       pending="",suffix="",sales=False,needs_registration=True)
                    require(owner_valid(db,owner))
                stage="wallet"
                if request.method=="GET":
                    return jsonify(status(db,owner,session,now))
                if action=="connect":
                    url,proof=start(db,owner,session,now)
                    response=jsonify(url=url)
                    response.set_cookie(COOKIE,proof,max_age=TTL,secure=True,httponly=True,samesite="Lax",path="/")
                    return response
                change(db,owner,session,action,now)
                return jsonify(ok=True)
        except Exception as exc:
            app.logger.warning("mp_wallet unavailable stage=%s type=%s",stage,type(exc).__name__)
            return jsonify(error="connection_unavailable"),409

    @app.get("/oauth/mercadopago/callback")
    def mp_seller_oauth_callback():
        try:
            require(configured() and len(request.args.getlist("state"))==len(request.args.getlist("code"))==1)
            with closing(commercial()) as db:
                callback(db,request.cookies.get(COOKIE,""),request.args["state"],request.args["code"],int(time.time()))
            message="Volte à aba Minha carteira e confirme a conta em até 10 minutos."
        except Exception:
            message="Não foi possível autorizar. Volte à carteira e inicie uma nova conexão."
        response=Response(message,mimetype="text/plain")
        response.headers["Cache-Control"]="no-store"
        response.headers["Referrer-Policy"]="no-referrer"
        response.delete_cookie(COOKIE,secure=True,httponly=True,samesite="Lax",path="/")
        return response
