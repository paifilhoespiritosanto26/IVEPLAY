"""Single-use mailbox ownership proof, scoped to one panel registration."""
import re
import time
from email.headerregistry import Address
from flask import jsonify, request
from google.cloud import firestore
import firestore_auth as auth
import founder_email_recovery as mail

ORIGIN = "https://iveplay-painel-homologacao.onrender.com"


def normalize(value):
    email = value.strip().lower() if isinstance(value, str) else ""
    if len(email)>254 or not re.fullmatch(r"[a-z0-9_+.-]+@[a-z0-9.-]+[.][a-z]{2,63}", email):
        raise ValueError("Invalid contact email")
    if Address(addr_spec=email).addr_spec != email:
        raise ValueError("Invalid contact email")
    return email


def direct(actor, role):
    return "manual:"+actor+":"+role


def purchase(sale, secret):
    return "sale:"+sale+":"+auth.digest(secret)


def ticket(db, scope, username, email):
    key = auth.digest(scope+":"+auth.username_key(username)+":"+auth.digest(normalize(email)))
    return auth.ref(db,"panel_email_enrollments",key)


def approval(db, tx, scope, username, email, now):
    doc=ticket(db,scope,username,email)
    row=doc.get(transaction=tx).to_dict() or {}
    if row.get("verified") is not True or row.get("expires",0)<=now:
        raise auth.AuthError("Email confirmation required")
    # Caller deletes the approval atomically with account creation or reservation.
    return doc


def confirm(db, key, code):
    if not isinstance(key,str) or not re.fullmatch("[a-f0-9]{64}",key):
        return False
    if not isinstance(code,str) or not re.fullmatch("[0-9]{6}",code):
        return False
    doc=auth.ref(db,"panel_email_enrollments",key)
    @firestore.transactional
    def apply(tx):
        row=doc.get(transaction=tx).to_dict() or {}
        now=int(time.time())
        if row.get("verified") or row.get("expires",0)<=now or row.get("errors",0)>=5:
            return False
        if not mail.matches(row,code,auth.digest,"(?!)"):
            mail.record_error(tx,doc,row)
            return False
        tx.set(doc,dict(verified=True,expires=now+1800))
        return True
    return apply(db.transaction())


def issue(db, data, session, source, allow_purchase):
    username=data.get("username")
    user_key=auth.username_key(username)
    email=normalize(data.get("email"))
    manual=data["action"]=="manual"
    role=data.get("role")
    if not manual:
        import mp_panel_sales as sales
        invite,secret=data.get("invite"),data.get("secret")
        if not (allow_purchase and sales.enabled() and isinstance(invite,str)
                and re.fullmatch("[A-Za-z0-9_-]{43}",invite) and isinstance(secret,str)
                and re.fullmatch("[a-f0-9]{64}",secret)):
            raise ValueError()
    code=mail.new_code()
    @firestore.transactional
    def reserve(tx):
        now=int(time.time())
        if manual:
            if not session or not isinstance(role,str):
                raise ValueError()
            actor,parent=auth.session_actor(db,tx,session,now)
            if not auth.can_create_panel(parent["role"],role):
                raise ValueError()
            scope=direct(actor,role)
            sender=actor
        else:
            sale=auth.digest(invite)
            row=sales.read(auth.ref(db,sales.SALES,sale),tx)
            if not row or row.get("state")!="open" or row.get("expires",0)<=now:
                raise ValueError()
            scope=purchase(sale,secret)
            sender=sale
        doc=ticket(db,scope,username,email)
        limits=[]
        for name,value,cap in (("source",source,30),("sender",sender,20),("address",email,5)):
            ref=auth.ref(db,"panel_email_limits",auth.digest(name+":"+value))
            item=ref.get(transaction=tx).to_dict() or {}
            count=item.get("count",0) if item.get("until",0)>now else 0
            if count>=cap or (name=="address" and now-item.get("sent",0)<60):
                return None
            limits.append((ref,dict(count=count+1,until=item["until"] if count else now+900,sent=now)))
        taken=auth.ref(db,"account_emails",auth.digest(email)).get(transaction=tx).exists or auth.ref(db,"usernames",user_key).get(transaction=tx).exists
        for ref,item in limits:
            tx.set(ref,item)
        if taken:
            return False
        tx.set(doc,dict(proof=mail.code_proof(code),expires=now+600,errors=0))
        return doc.id
    return reserve(db.transaction()),email,code


def register(app,db):
    app.config["PANEL_EMAIL_ENROLLMENT"]=True

    @app.post("/api/panel-enrollment")
    def enrollment():
        if request.headers.get("Origin")!=ORIGIN or not 0<(request.content_length or 0)<=2048:
            return jsonify(error="invalid"),403
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            return jsonify(error="invalid"),400
        action=data.get("action")
        if action=="confirm":
            if confirm(db,data.get("ticket"),data.get("code")):
                return jsonify(ok=True)
            return jsonify(error="invalid_code"),400
        if action not in ("manual","purchase"):
            return jsonify(error="invalid"),400
        if not mail.ready():
            return jsonify(error="mail_unavailable"),503
        header=request.headers.get("Authorization","")
        try:
            key,email,code=issue(db,data,header[7:] if header.startswith("Bearer ") else "",
                                 request.remote_addr or "unknown","panel_pix_notice" in app.extensions)
        except (auth.AuthError,ValueError,TypeError):
            return jsonify(error="invalid"),400
        if key is None:
            return jsonify(error="limit"),429
        if not key:
            return jsonify(error="unavailable"),409
        try:
            mail.deliver(email,code,"enrollment",manual_link=(
                ORIGIN+"/static/panel-sale.html#confirmar="+key if action=="manual" else None),
                username=data["username"])
        except Exception as exc:
            mail.report_error("enrollment",exc)
            return jsonify(error="mail_unavailable"),503
        mail.mail_log.info("panel_mail purpose=enrollment result=accepted mode=%s",action)
        return jsonify(ok=True) if action=="manual" else jsonify(ticket=key)
