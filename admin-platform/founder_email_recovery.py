"""Panel recovery using a verified, unique address. Contact metadata is never a credential."""
import os
import logging
import re
import hmac
import time
import secrets
import smtplib
import ssl
from email.message import EmailMessage


mail_log=logging.getLogger("iveplay.panel_mail")
mail_log.setLevel(logging.INFO)
if not mail_log.handlers:
    mail_log.addHandler(logging.StreamHandler())
mail_log.propagate=False


def report_error(purpose,exc):
    # SMTP exceptions can contain addresses and server responses.
    reason=("authentication" if isinstance(exc,smtplib.SMTPAuthenticationError)
            else "recipient" if isinstance(exc,smtplib.SMTPRecipientsRefused)
            else "timeout" if isinstance(exc,TimeoutError)
            else "connection" if isinstance(exc,OSError) else "other")
    mail_log.warning("panel_mail purpose=%s result=failed reason=%s type=%s errno=%s smtp=%s",
                     purpose,reason,type(exc).__name__,getattr(exc,"errno",None),
                     getattr(exc,"smtp_code",None))


def ready():
    return (os.getenv("IVEPLAY_RECOVERY_ENABLED") == "yes"
            and not os.getenv("FIRESTORE_EMULATOR_HOST")
            and all(os.getenv("IVEPLAY_SMTP_"+k) for k in ("HOST","USER","PASSWORD","FROM")))


def smtp_session():
    host=os.environ["IVEPLAY_SMTP_HOST"].strip()
    user=os.environ["IVEPLAY_SMTP_USER"].strip()
    password=os.environ["IVEPLAY_SMTP_PASSWORD"]
    gmail=host=="smtp.gmail.com"
    if gmail:
        password="".join(password.split())
    context=ssl.create_default_context()
    for port in ((465,587) if gmail else (465,)):
        smtp=None
        stage="connect"
        try:
            if port==465:
                smtp=smtplib.SMTP_SSL(host,465,timeout=5,context=context)
            else:
                smtp=smtplib.SMTP(host,587,timeout=5)
                stage="starttls"
                smtp.starttls(context=context)
            stage="greeting"
            smtp.ehlo_or_helo_if_needed()
            stage="login"
            if gmail and "PLAIN" in smtp.esmtp_features.get("auth","").upper().split():
                # SMTP.login may retry a rejected password with other SASL
                # mechanisms, obscuring the original Gmail response.
                smtp.user=user
                smtp.password=password
                smtp.auth("PLAIN",smtp.auth_plain)
            else:
                smtp.login(user,password)
            mail_log.info("panel_mail purpose=login result=authenticated port=%s",port)
            return smtp
        except Exception as exc:
            if smtp is not None:
                smtp.close()
            report_error(f"{stage}_{port}",exc)
            if (not gmail or port!=465 or isinstance(exc,(ssl.SSLCertVerificationError,smtplib.SMTPResponseException))
                    or not isinstance(exc,(ConnectionError,TimeoutError,smtplib.SMTPServerDisconnected))):
                raise


def check_connection():
    try:
        with smtp_session() as smtp:
            if smtp.noop()[0]!=250:
                raise ConnectionError()
        mail_log.info("panel_mail purpose=connection result=authenticated")
    except Exception as exc:
        report_error("connection",exc)


def deliver(address, code, purpose, *, manual_link=None, username=None):
    message = EmailMessage()
    message["From"] = os.environ["IVEPLAY_SMTP_FROM"]
    message["To"] = address
    action = "confirmar seu e-mail" if purpose == "verify" else "redefinir sua senha"
    message["Subject"] = "IVEPLAY • Código para " + action
    message.set_content(f"Use este código no painel IVEPLAY para {action}. Ele expira em 10 minutos.\n\n{code}\n\nNunca compartilhe o código. Se você não solicitou, ignore esta mensagem.")
    if purpose=="enrollment":
        message.replace_header("Subject","IVEPLAY • Confirmar cadastro do painel")
        step=("Abra este link e digite o código no seu dispositivo.\n"+manual_link if manual_link
              else "Digite o código na página de compra que você abriu, antes de gerar o Pix.")
        message.set_content(f"Confirme o cadastro do usuário {username} apenas se você solicitou este painel.\n\n{step}\n\n{code}\n\nO código vale 10 minutos. Não compartilhe com o vendedor ou terceiros. Este endereço será usado para recuperar a senha.")
    if purpose=="first_access":
        message.replace_header("Subject","IVEPLAY • Recuperação de acesso à revenda")
        message.set_content(f"Na entrada do painel IVEPLAY, toque em Tenho um código de recuperação. Informe seu usuário, o código abaixo e uma senha nova de pelo menos 8 caracteres. Ao concluir, este e-mail será vinculado à sua conta para as próximas recuperações.\n\n{code}\n\nVálido por 15 minutos. Não compartilhe o código. Se não solicitou, ignore esta mensagem.")
    with smtp_session() as smtp:
        smtp.send_message(message)


def new_code():
    return f"{secrets.randbelow(1_000_000):06d}"


def code_proof(code):
    from werkzeug.security import generate_password_hash
    return generate_password_hash(code, method="pbkdf2:sha256:600000")


def matches(ticket, code, digest, legacy_pattern):
    if not isinstance(code,str) or ticket.get("errors",0)>=5:
        return False
    proof=ticket.get("proof","")
    if proof.startswith("pbkdf2:"):
        from werkzeug.security import check_password_hash
        return bool(re.fullmatch("[0-9]{6}",code)) and check_password_hash(proof,code)
    # Outstanding codes issued before the update expire within 15 minutes.
    return bool(re.fullmatch(legacy_pattern,code)) and hmac.compare_digest(proof,digest(code))


def record_error(tx, doc, ticket):
    tx.update(doc,{"errors":ticket.get("errors",0)+1})


def valid(ticket, account, purpose, code, now, digest):
    return (ticket.get("purpose")==purpose and ticket.get("expires",0)>now
            and ticket.get("epoch")==account.get("session_epoch",0)
            and ticket.get("address")==digest(account["email"])
            and matches(ticket,code,digest,"[a-f0-9]{24}"))


def register(app, db):
    from flask import request, jsonify
    import firestore_auth as auth
    from google.cloud import firestore
    from werkzeug.security import generate_password_hash, check_password_hash


    # Temporary operator opt-in. Authenticate without sending any message.
    until=os.getenv("IVEPLAY_MAIL_CHECK_UNTIL","")
    if re.fullmatch("[0-9]{10}",until) and 0<int(until)-time.time()<=1800 and ready():
        import threading
        threading.Thread(target=check_connection,daemon=True).start()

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
        code=new_code()
        reason="not_eligible"

        @firestore.transactional
        def action(tx):
            nonlocal reason
            reason="not_eligible"
            def read(col,key):
                return auth.ref(db,col,key).get(transaction=tx).to_dict() or {}
            value=data.get("email","")
            if not isinstance(value,str):
                return False
            email=value.strip().lower()
            if purpose=="verify":
                head=request.headers.get("Authorization","")
                if not head.startswith("Bearer "):
                    return False
                ident,user=auth.session_actor(db,tx,head[7:],now)
                if not submitted and not check_password_hash(user["password_hash"],data["password"]):
                    return False
                # Existing login addresses cannot be changed through enrollment.
                if user.get("email"):
                    if email and email!=user["email"]:
                        return False
                    email=user["email"]
                elif user["role"]=="super_admin":
                    return False
            if (not email or len(email)>254 or not re.fullmatch(
                    r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+",email)):
                return False
            index=auth.ref(db,"account_emails",auth.digest(email))
            entry=index.get(transaction=tx).to_dict()
            if purpose=="reset":
                ident=(entry or {}).get("account_id")
                if not ident or entry!={"account_id":ident}:
                    reason="no_binding"
                    return False
                try:
                    user=auth.account_chain(db,tx,ident,now)[ident]
                except auth.AuthError:
                    reason="account_unavailable"
                    return False
                # The unique buyer address is reserved during registration. A first
                # reset can prove possession. Never use seller-editable contact_email.
                if user.get("email")!=email:
                    return False
                if user["role"]=="super_admin" and user.get("email_verified") is not True:
                    return False
            elif entry!=({"account_id":ident} if user.get("email") else None):
                return False
            if user.get("source")=="hosted_panel_sandbox_login":
                return False
            if user["role"]=="super_admin" and read("system","super_admin").get("account_id")!=ident:
                return False
            key=ident+"_"+purpose
            doc=auth.ref(db,"founder_email_challenges",key)
            ticket=doc.get(transaction=tx).to_dict() or {}
            if not submitted:
                if now-ticket.get("issued",0)<180:
                    reason="cooldown"
                    return None
                tx.set(doc,dict(purpose=purpose,issued=now,expires=now+600,proof=code_proof(code),
                                 address=auth.digest(email),epoch=user.get("session_epoch",0)))
                return email
            if not valid(ticket,dict(user,email=email),purpose,data["code"],now,auth.digest):
                if ticket.get("expires",0)>now and ticket.get("errors",0)<5:
                    record_error(tx,doc,ticket)
                return False
            if purpose=="verify" and not user.get("email"):
                tx.create(index,{"account_id":ident})
            changes={"email_verified":True,"email":email} if purpose=="verify" else {
                "email_verified":True,"password_hash":generate_password_hash(data["password"]),
                "session_epoch":user.get("session_epoch",0)+1}
            tx.update(auth.ref(db,"accounts",ident),changes)
            tx.delete(doc)
            return True

        result=action(db.transaction())
        if result is None and purpose=="verify":
            return jsonify(error="retry_later"),429
        if isinstance(result,str):
            try:
                deliver(result,code,purpose)
                mail_log.info("panel_mail purpose=%s result=accepted",purpose)
            except Exception as exc:
                report_error(purpose,exc)
                if purpose=="verify":
                    return jsonify(error="mail_unavailable"),503
        elif not submitted:
            mail_log.info("panel_mail purpose=%s result=not_sent reason=%s",purpose,reason)
        if not submitted and purpose=="reset":
            return jsonify(ok=True)
        return (jsonify(ok=True) if result else (jsonify(error="invalid"),400))
