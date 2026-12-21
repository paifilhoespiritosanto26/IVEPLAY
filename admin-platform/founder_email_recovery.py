"""Founder recovery. Only an authenticated founder may enroll the fixed bootstrap address."""
import os
import re
import hmac
import time
import secrets
import smtplib
import ssl
from email.message import EmailMessage


def ready():
    return (os.getenv("IVEPLAY_RECOVERY_ENABLED") == "yes"
            and not os.getenv("FIRESTORE_EMULATOR_HOST")
            and all(os.getenv("IVEPLAY_SMTP_"+k) for k in ("HOST","USER","PASSWORD","FROM")))


def deliver(address, code, purpose):
    message = EmailMessage()
    message["From"] = os.environ["IVEPLAY_SMTP_FROM"]
    message["To"] = address
    action = "confirmar seu e-mail" if purpose == "verify" else "redefinir sua senha"
    message["Subject"] = "IVEPLAY • Código para " + action
    message.set_content(f"Use este código no Chef Fundador para {action}. Ele expira em 10 minutos.\n\n{code}\n\nNunca compartilhe o código. Se você não solicitou, ignore esta mensagem.")
    with smtplib.SMTP_SSL(os.environ["IVEPLAY_SMTP_HOST"],465,timeout=6,
                          context=ssl.create_default_context()) as smtp:
        smtp.login(os.environ["IVEPLAY_SMTP_USER"],os.environ["IVEPLAY_SMTP_PASSWORD"])
        smtp.send_message(message)


def valid(ticket, account, purpose, code, now, digest):
    return (ticket.get("purpose")==purpose and ticket.get("expires",0)>now
            and ticket.get("epoch")==account.get("session_epoch",0)
            and ticket.get("address")==digest(account["email"])
            and isinstance(code,str) and re.fullmatch("[a-f0-9]{24}",code) is not None
            and hmac.compare_digest(ticket.get("proof",""),digest(code)))


def register(app, db):
    from flask import request, jsonify
    import firestore_auth as auth
    from google.cloud import firestore
    from werkzeug.security import generate_password_hash, check_password_hash

    @app.post("/api/founder/email-recovery")
    def recovery():
        if not ready():
            return jsonify(error="mail_unavailable"),503
        if (request.headers.get("Origin")!="https://iveplay-painel-homologacao.onrender.com"
                or not 0 < (request.content_length or 0) <= 4096):
            return jsonify(error="invalid"),403
        data = request.get_json(silent=True)
        if not isinstance(data,dict) or data.get("purpose") not in ("verify","reset"):
            return jsonify(error="invalid"),400
        purpose=data["purpose"]
        now=int(time.time())
        submitted="code" in data
        if submitted and purpose=="reset":
            auth.require_password(data.get("password"))
        if purpose=="verify" and not submitted:
            auth.require_password(data.get("password"),1)
        @firestore.transactional
        def reserve(tx):
            # Separate from login limits. Never lock a user out of their panel.
            bucket=auth.ref(db,"founder_email_limits",auth.digest(
                purpose + ":" + str(request.remote_addr)))
            row=bucket.get(transaction=tx).to_dict() or {}
            start=row.get("start",0)
            count=row.get("count",0)
            if now-start>=900:
                start,count=now,0
            if count>=10:
                return False
            tx.set(bucket,{"start":start,"count":count+1})
            return True
        if not reserve(db.transaction()):
            return jsonify(error="retry_later"),429
        code=secrets.token_hex(12)

        @firestore.transactional
        def action(tx):
            def read(col,key):
                return auth.ref(db,col,key).get(transaction=tx).to_dict() or {}
            ident=read("system","super_admin").get("account_id")
            if not ident:
                return False
            user=auth.account_chain(db,tx,ident,now)[ident]
            email=user.get("email")
            if (user.get("role")!="super_admin" or user.get("parent_id") is not None
                    or not email or not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+",email)
                    or read("account_emails",auth.digest(email))!={"account_id":ident}):
                return False
            if purpose=="verify":
                head=request.headers.get("Authorization","")
                if not head.startswith("Bearer ") or auth.session_actor(db,tx,head[7:],now)[0]!=ident:
                    return False
                if not submitted and not check_password_hash(user["password_hash"],data["password"]):
                    return False
            elif (user.get("email_verified") is not True or not isinstance(data.get("email"),str)
                  or data["email"].strip().lower()!=email):
                return False
            key=ident+"_"+purpose
            doc=auth.ref(db,"founder_email_challenges",key)
            ticket=doc.get(transaction=tx).to_dict() or {}
            if not submitted:
                if now-ticket.get("issued",0)<180:
                    return False
                tx.set(doc,dict(purpose=purpose,issued=now,expires=now+600,proof=auth.digest(code),
                                 address=auth.digest(email),epoch=user.get("session_epoch",0)))
                return email
            if not valid(ticket,user,purpose,data["code"],now,auth.digest):
                return False
            changes={"email_verified":True} if purpose=="verify" else {
                "password_hash":generate_password_hash(data["password"]),
                "session_epoch":user.get("session_epoch",0)+1}
            tx.update(auth.ref(db,"accounts",ident),changes)
            tx.delete(doc)
            return True

        result=action(db.transaction())
        if isinstance(result,str):
            try:
                deliver(result,code,purpose)
            except Exception:
                app.logger.warning("Founder recovery mail unavailable")
                if purpose=="verify":
                    return jsonify(error="mail_unavailable"),503
        if not submitted and purpose=="reset":
            return jsonify(ok=True)
        return (jsonify(ok=True) if result else (jsonify(error="invalid"),400))
