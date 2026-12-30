"""Single-use monthly panel invitations. No MAC, stream or sandbox balance changes."""
import os
import re
import secrets
import time
import uuid
from contextlib import closing
from google.cloud import firestore
from werkzeug.security import generate_password_hash

import firestore_auth as auth
import mp_orders as mp
import mp_pix
from mp_orders import require
from firestore_auth import ref, digest, AuthError
from firestore_permissions import can_create_panel, has_intrinsic_unlimited_credits
from firestore_panel_sale_registration import validate_buyer
from founder_sale_inbox import panel_binding
from resale_prices import MONTHLY, validate_offer

FLAG = "IVEPLAY_MP_PANEL_SALES"
SALES = "mp_panel_sales"
ORDERS = "mp_panel_orders"
DAY = 86400


def enabled():
    return os.getenv(FLAG) == "yes" and os.getenv("IVEPLAY_MP_FOUNDER_CHECKOUT") == "yes"


def merchant_api(owner, expected=None):
    import mp_wallet
    import mp_merchants
    from commercial_resellers import owner_valid
    with closing(mp_wallet.commercial()) as db:
        require(owner_valid(db, owner))
        seller = mp_merchants.merchant(owner, os.environ, db)
        require(expected is None or seller == expected)
        call = mp_merchants.authorized_api(owner, seller, mp.api, db)
    mp.verify_account(seller, call)
    return seller, call


def read(doc, tx=None):
    return doc.get(transaction=tx).to_dict() or {}


def check_seller(db, tx, row, now, margin=0):
    ident = row["seller_id"]
    actor = auth.account_chain(db, tx, ident, now)[ident]
    require(can_create_panel(actor["role"], row["role"]))
    require(row["mode"] == "monthly")
    validate_offer(actor["role"], row["role"], "monthly", row["days"], row["price_cents"])
    until = now + 30*DAY + margin
    require(actor.get("expires_at") is None or actor["expires_at"] >= until)
    if not has_intrinsic_unlimited_credits(actor["role"]):
        wallet = read(ref(db,"credit_wallets",ident),tx)
        require((wallet.get("unlimited_until") or 0) >= until)
    owner = panel_binding(db,tx,ident,actor)
    require(owner and owner == row.get("owner",owner))
    return owner


def invite(db, session, offer_id):
    require(re.fullmatch("[A-Za-z0-9_-]{32}",offer_id))
    token = secrets.token_urlsafe(32)
    @firestore.transactional
    def authorize(tx, merchant=None):
        now = int(time.time())
        ident,_ = auth.session_actor(db,tx,session,now)
        offer = read(ref(db,"hosted_panel_offer_previews",offer_id),tx)
        require(offer.get("active") is True and offer["seller_id"] == ident)
        owner = check_seller(db,tx,offer,now,3600)
        if merchant:
            require(owner == merchant[0])
            terms = {key:offer[key] for key in ("seller_id","role","mode","days","price_cents")}
            tx.create(ref(db,SALES,digest(token)),dict(terms,owner=owner,merchant=merchant[1],
                      offer=offer_id,expires=now+DAY,state="open"))
        return owner
    owner = authorize(db.transaction())
    uid,_ = merchant_api(owner)
    authorize(db.transaction(),(owner,uid))
    return token


def check_offer(db,tx,row,now):
    require(row.get("state")=="open" and row["expires"]>now)
    offer = read(ref(db,"hosted_panel_offer_previews",row["offer"]),tx)
    require(offer.get("active") is True and all(offer[k]==row[k] for k in
            ("seller_id","role","mode","days","price_cents")))
    check_seller(db,tx,row,now,3600)


def reserve(db,doc,buyer,secret):
    require(isinstance(buyer,dict) and set(buyer)=={
        "full_name","email","whatsapp","username","password","confirm_password"})
    key = validate_buyer(**buyer)
    contact = auth.normalize_panel_contact(buyer["full_name"],buyer["email"].lower(),buyer["whatsapp"])
    email = contact.pop("contact_email")
    password_hash = generate_password_hash(buyer["password"])
    @firestore.transactional
    def apply(tx):
        row = read(doc,tx)
        now = int(time.time())
        check_offer(db,tx,row,now)
        uid = uuid.uuid4().hex
        indices = [ref(db,"usernames",key),ref(db,"account_emails",digest(email))]
        require(not any(i.get(transaction=tx).exists for i in indices))
        for index in indices:
            tx.create(index,dict(account_id=uid,panel_reservation=doc.id))
        account = dict(contact,id=uid,username=buyer["username"],email=email,
                       email_verified=False,password_hash=password_hash)
        tx.update(doc,dict(account=account,secret=digest(secret),state="creating",
                           reference="panel-"+uuid.uuid4().hex,started=now))
    apply(db.transaction())


def create_order(row,call):
    amount = f'{MONTHLY[row["role"]]//100}.00'
    reference = row["reference"]
    payload = dict(type="online",processing_mode="automatic",external_reference=reference,
        total_amount=amount,payer=dict(email=row["account"]["email"]),
        items=[dict(title="IVEPLAY - Painel "+row["role"]+" 30 dias",quantity=1,unit_price=amount)],
        transactions=dict(payments=[dict(amount=amount,expiration_time="PT1H",
            payment_method=dict(id="pix",type="bank_transfer"))]))
    key = str(uuid.uuid5(uuid.NAMESPACE_URL,"iveplay:panel:"+reference))
    data = call("/v1/orders",payload,key)
    return mp_pix.validate_amount(data,row["merchant"],reference,row["price_cents"])


def bind(db,doc,row,oid):
    @firestore.transactional
    def apply(tx):
        current = read(doc,tx)
        if current.get("oid")==oid:
            return
        require(current["state"]=="creating" and current["reference"]==row["reference"])
        tx.create(ref(db,ORDERS,oid),{"sale":doc.id,"merchant":row["merchant"]})
        tx.update(doc,dict(oid=oid,state="pending"))
    apply(db.transaction())


def finish(db,doc,oid,state):
    @firestore.transactional
    def apply(tx):
        row = read(doc,tx)
        require(row.get("oid")==oid)
        if row["state"]!="pending":
            return row["state"]
        if state["status"]=="review":
            tx.update(doc,dict(state="review"))
            return "review"
        account = row["account"]
        uid = account["id"]
        indices = [ref(db,"usernames",auth.username_key(account["username"])),
                   ref(db,"account_emails",digest(account["email"]))]
        require(all(read(idx,tx)==dict(account_id=uid,panel_reservation=doc.id) for idx in indices))
        clear = dict(account=firestore.DELETE_FIELD)
        if state["status"]=="closed":
            for idx in indices:
                tx.delete(idx)
            tx.update(doc,dict(clear,state="closed"))
            return "closed"
        require(state["status"]=="paid")
        now = int(time.time())
        try:
            check_seller(db,tx,row,now)
        except (AuthError,ValueError):
            tx.update(doc,dict(state="review",payment=state["payment"]))
            return "review"
        expiry = now+30*DAY
        seller = row["seller_id"]
        tx.create(ref(db,"mp_panel_payments",state["payment"]),dict(order=oid,sale=doc.id))
        for idx in indices:
            tx.set(idx,{"account_id":uid})
        tx.create(ref(db,"accounts",uid),dict(account,parent_id=seller,role=row["role"],
                  status="active",mode="monthly",created_at=now,expires_at=expiry,
                  monthly_price_cents=row["price_cents"]))
        tx.create(ref(db,"credit_wallets",uid),dict(account_id=uid,balance=0,unlimited_until=expiry))
        tx.create(ref(db,"audit_events",doc.id),dict(actor_id=seller,target_id=uid,
                  action="panel.mp.activated",created_at=now))
        notice = ref(db,"notification_inboxes",seller).collection("items").document("panel_"+uid)
        tx.create(notice,dict(title="Pagamento de painel confirmado",
                  body="Painel mensal ativado por 30 dias.",category="sales",created_at=now,
                  read=False,push_pending=False))
        tx.update(doc,dict(clear,state="active",payment=state["payment"],account_id=uid,activated_at=now))
        return "active"
    return apply(db.transaction())


def reconcile(db,doc,row,call):
    oid = row["oid"]
    mp.checkout_link(oid)
    data = call("/v1/orders/"+oid)
    expected = MONTHLY[row["role"]]
    require(expected==row["price_cents"])
    require(mp_pix.validate_amount(data,row["merchant"],row["reference"],expected)==oid)
    state = mp.payment_state(data,expected,pix=True)
    if state["status"]=="pending":
        return state
    return dict(status=finish(db,doc,oid,state))


def notification(db,oid,merchant):
    binding = read(ref(db,ORDERS,oid))
    if not binding:
        return False
    require(binding["merchant"]==merchant)
    doc = ref(db,SALES,binding["sale"])
    row = read(doc)
    require(row["merchant"]==merchant and row["oid"]==oid)
    if row["state"]=="pending":
        _,call = merchant_api(row["owner"],merchant)
        return reconcile(db,doc,row,call)["status"]
    return row["state"]


def checkout(db,payload):
    require(isinstance(payload,dict))
    token = payload.get("invite")
    secret = payload.get("secret")
    require(isinstance(token,str) and re.fullmatch("[A-Za-z0-9_-]{43}",token))
    require(isinstance(secret,str) and re.fullmatch("[a-f0-9]{64}",secret))
    keys = {"invite","secret","action"}
    start = payload.get("action")=="start"
    require(start or payload.get("action")=="status")
    require(set(payload)==(keys|{"buyer","confirm"} if start else keys))
    doc = ref(db,SALES,digest(token))
    row = read(doc)
    require(row)
    if row["state"]=="open":
        if not start:
            require(row["expires"]>int(time.time()))
            return dict(status="open",role=row["role"],price_cents=row["price_cents"])
        require(payload["confirm"]=="PIX_PANEL_30_DAYS" and row["expires"]>int(time.time()))
        _,call = merchant_api(row["owner"],row["merchant"])
        reserve(db,doc,payload["buyer"],secret)
        row = read(doc)
    else:
        require(secrets.compare_digest(row["secret"],digest(secret)))
        if row["state"] not in ("creating","pending"):
            return dict(status=row["state"],role=row["role"])
        _,call = merchant_api(row["owner"],row["merchant"])
    if row["state"]=="creating":
        # Never retry an uncertain POST with a new idempotency key.
        require(0<=int(time.time())-row["started"]<3600)
        oid = create_order(row,call)
        bind(db,doc,row,oid)
        row = read(doc)
    return dict(reconcile(db,doc,row,call),role=row["role"])


def register(app,db):
    from flask import request,jsonify
    from panel_registry import customer_service
    if not enabled() or customer_service():
        return
    app.extensions["panel_pix_notice"] = lambda oid,uid: notification(db,oid,uid)

    @app.post("/api/panel-sale/mp")
    def mp_panel_request():
        if not enabled() or request.headers.get("Origin")!="https://"+request.host:
            return jsonify(error="unavailable"),403
        data = request.get_json(silent=True)
        if not isinstance(data,dict):
            return jsonify(error="invalid"),400
        try:
            if data.get("action")=="invite":
                header = request.headers.get("Authorization","")
                require(header.startswith("Bearer ") and set(data)=={"action","offer_id"})
                return jsonify(invite=invite(db,header[7:],data["offer_id"]))
            return jsonify(checkout(db,data))
        except (AuthError,ValueError,TypeError):
            return jsonify(error="panel_unavailable"),409
        except Exception:
            return jsonify(error="check_same_invitation"),503
