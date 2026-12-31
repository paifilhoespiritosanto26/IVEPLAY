"""Isolated Flask API for emulator integration tests; not production entrypoint."""
import os
import re
import time
import uuid
import secrets
from urllib.parse import urlsplit, urlencode
from flask import Flask, request, jsonify, redirect
from google.cloud import firestore
import firestore_auth as auth
from firestore_catalog import save_app, list_apps
from firestore_permissions import has_intrinsic_unlimited_credits
from firestore_registration import create_invite, register_invited
import firestore_devices as devices
from firestore_activation import activate_annual, ActivationError
from firestore_credits import transfer_credits
from firestore_plans import grant_monthly_plan
from firestore_referrals import get_or_create_code, resolve_referral, resolve_in_transaction, ReferralError

def create_app(client):
    app=Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"]=32768
    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options","nosniff")
        response.headers.setdefault("X-Frame-Options","DENY")
        response.headers.setdefault("Referrer-Policy","no-referrer")
        response.headers.setdefault("Permissions-Policy","camera=(), microphone=(), geolocation=()")
        if request.path=="/static/panel-worker.js":
            response.headers["Service-Worker-Allowed"]="/admin"
            response.headers["Cache-Control"]="no-cache"
        if request.path.startswith("/api/") or request.path=="/admin":
            response.headers["Cache-Control"]="no-store"
        return response
    def body():
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            raise ValueError("Invalid body")
        return data
    def token():
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        return header[7:]
    @app.errorhandler(auth.AuthError)
    def auth_error(error):
        return jsonify(error="Access denied"),403
    @app.errorhandler(ActivationError)
    def financial_error(error):
        return jsonify(error="Financial operation denied"),409
    @app.errorhandler(ReferralError)
    @app.errorhandler(devices.DeviceError)
    @app.errorhandler(ValueError)
    def device_error(error):
        return jsonify(error="Invalid operation"),400
    @app.get("/health")
    def health():
        return jsonify(ok=True,mode="emulator")
    @app.post("/api/login")
    def login():
        d=body()
        from firestore_login_limit import reserve_login_attempt
        allowed,retry=reserve_login_attempt(client,d.get("username"),request.remote_addr)
        if not allowed:
            response=jsonify(error="Too many login attempts")
            response.headers["Retry-After"]=str(retry)
            return response,429
        try:
            remember = d.get("remember") is True and request.headers.get("Origin")==("https://"+request.host)
            result=auth.login(client,d.get("username"),d.get("password"),remember=remember)
        except auth.AuthError as error:
            # Fixed diagnostic labels only: never log credentials or identifiers.
            reason={
                "Invalid username":"username_format",
                "Invalid password":"password_format",
                "Invalid credentials":"credentials_rejected",
                "Inactive account":"account_inactive",
                "Invalid hierarchy":"hierarchy_invalid",
                "Invalid parent role":"parent_role_invalid",
                "Invalid root":"root_invalid",
                "Expired account":"account_expired",
            }.get(str(error),"other_auth_rejection")
            app.logger.warning("login_rejected reason=%s",reason)
            raise
        response=jsonify(result)
        if remember:
            response.set_cookie("iveplay_panel_session",result["token"],max_age=result["expires_in"],secure=True,httponly=True,samesite="Strict",path="/api/")
        elif d.get("remember") is False:
            response.delete_cookie("iveplay_panel_session",path="/api/",secure=True,httponly=True,samesite="Strict")
        return response
    @app.post("/api/session/resume")
    def resume_session():
        if request.headers.get("Origin")!=("https://"+request.host):
            raise auth.AuthError("Invalid origin")
        requested=(request.get_json(silent=True) or {})
        if not isinstance(requested,dict):
            raise ValueError("Invalid panel")
        session=request.cookies.get("iveplay_panel_session","")
        @firestore.transactional
        def resume(tx):
            ident,actor=auth.session_actor(client,tx,session,int(time.time()))
            if requested.get("panel") is not None and requested["panel"] != actor["role"]:
                raise auth.AuthError("Different panel")
            return {"token":session,"role":actor["role"]}
        return jsonify(resume(client.transaction()))
    @app.get("/api/messages")
    def messages_contacts():
        from firestore_messages import contacts
        return jsonify(contacts(client,token()))

    @app.get("/api/messages/<peer>")
    def messages_read(peer):
        from firestore_messages import conversation
        return jsonify(conversation(client,token(),peer))

    @app.post("/api/messages/<peer>")
    def messages_send(peer):
        from firestore_messages import conversation
        data=body()
        if set(data)!={"text"} or not isinstance(data["text"],str):
            raise ValueError("Invalid message")
        return jsonify(conversation(client,token(),peer,data["text"])),201

    @app.get("/api/support/history")
    def support_history():
        from firestore_support_history import history
        return jsonify(history(client,token()))

    @app.post("/api/support/history")
    def support_add_topic():
        from firestore_support_history import add_topic
        session=token()
        data=body()
        if set(data)!={"topic"}:
            raise ValueError("Invalid support request")
        return jsonify(add_topic(client,session,data["topic"]))

    @app.delete("/api/support/history")
    def support_clear_history():
        from firestore_support_history import clear_history
        return jsonify(clear_history(client,token()))

    @app.post("/api/logout")
    def logout():
        auth.logout(client,token())
        response=app.make_response(("",204))
        response.delete_cookie("iveplay_panel_session",path="/api/",secure=True,httponly=True,samesite="Strict")
        return response
    @app.post("/api/session/change-password")
    def change_password():
        session=token()
        data=body()
        current=data.get("current_password")
        new=data.get("new_password")
        auth.require_password(current,1)
        auth.require_password(new)
        if new!=data.get("confirm_password") or new==current:
            raise ValueError("Invalid new password")
        from werkzeug.security import check_password_hash, generate_password_hash
        t=int(time.time())
        @firestore.transactional
        def change(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            if not check_password_hash(actor["password_hash"],current):
                raise auth.AuthError("Invalid credentials")
            tx.update(auth.ref(client,"accounts",ident),{"password_hash":generate_password_hash(new),"session_epoch":actor.get("session_epoch",0)+1})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"session.password_changed","target_id":ident,"created_at":t})
            return {"ok":True,"reauthenticate":True}
        response=jsonify(change(client.transaction()))
        response.headers["Cache-Control"]="no-store"
        return response
    @app.post("/api/session/revoke-all")
    def revoke_all_sessions():
        session=token()
        password=body().get("password")
        auth.require_password(password,1)
        from werkzeug.security import check_password_hash
        t=int(time.time())
        @firestore.transactional
        def revoke(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            if not check_password_hash(actor["password_hash"],password):
                raise auth.AuthError("Invalid credentials")
            tx.update(auth.ref(client,"accounts",ident),{"session_epoch":actor.get("session_epoch",0)+1})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"session.revoke_all","target_id":ident,"created_at":t})
            return {"ok":True,"reauthenticate":True}
        response=jsonify(revoke(client.transaction()))
        response.headers["Cache-Control"]="no-store"
        return response
    @app.post("/api/panels")
    def panel():
        d=body()
        session=token()
        # Authenticate before returning scoped creation feedback.
        @firestore.transactional
        def verify(tx):
            ident,actor=auth.session_actor(client,tx,session,int(time.time()))
            if not auth.can_create_panel(actor["role"],d.get("role")):
                raise auth.AuthError("Forbidden")
        verify(client.transaction())
        try:
            return jsonify(auth.create_panel(client,token(),d.get("username"),d.get("password"),d.get("role"),d.get("days"),d.get("mode","monthly"),full_name=d.get("full_name"),email=d.get("email"),whatsapp=d.get("whatsapp"),initial_credits=d.get("initial_credits",0),unit_price_cents=d.get("unit_price_cents"),require_enrollment=app.config.get("PANEL_EMAIL_ENROLLMENT",False))),201
        except auth.AuthError as exc:
            reasons={"Email confirmation required":"email_confirmation","Invalid username":"username_format","Invalid password":"password_format","Username unavailable":"username_unavailable","Insufficient credits":"insufficient_credits","Invalid initial credits":"credits_format","Invalid contact email":"email_format","Invalid contact phone":"phone_format","Invalid contact details":"contact_format","Invalid panel parameters":"panel_format","Seller plan does not cover requested period":"plan_period"}
            reason=reasons.get(str(exc))
            if not reason:
                raise
            return jsonify(error="Panel creation rejected",reason=reason),403
    @app.patch("/api/panels/<ident>")
    def panel_status(ident):
        return jsonify(auth.set_panel_status(client,token(),ident,body().get("status")))
    @app.put("/api/panels/<ident>/contact")
    def panel_contact(ident):
        d=body()
        if set(d)!={"full_name","email","whatsapp"}:
            raise ValueError("Invalid contact fields")
        return jsonify(auth.update_child_panel_contact(client,token(),ident,d["full_name"],d["email"],d["whatsapp"]))
    @app.post("/api/panels/<ident>/reset-password")
    def panel_password_reset(ident):
        d=body()
        if set(d)!={"current_password","new_password","confirm_password"} or d["new_password"]!=d["confirm_password"]:
            raise ValueError("Invalid password confirmation")
        return jsonify(auth.reset_child_panel_password(client,token(),ident,d["current_password"],d["new_password"]))
    @app.post("/api/panel-invites")
    def panel_invite():
        d=body()
        return jsonify(create_invite(client,token(),d.get("role"),d.get("mode"),d.get("days"))),201
    @app.post("/api/register")
    def register_panel():
        d=body()
        return jsonify(register_invited(client,d.get("code"),d.get("full_name"),d.get("email"),d.get("whatsapp"),d.get("username"),d.get("password"),d.get("confirm_password"))),201
    @app.post("/api/device/register")
    def register():
        d=body()
        return jsonify(devices.register(client,d.get("app"),d.get("device_key"),d.get("referral_code"))),201
    @app.get("/api/device/<ident>")
    def status(ident):
        return jsonify(devices.status(client,ident,token()))
    @app.post("/api/device/<ident>/trial")
    def trial(ident):
        return jsonify(devices.trial(client,ident,token()))
    @app.post("/api/device/<ident>/claim-code")
    def pairing(ident):
        return jsonify(devices.claim_code(client,ident,token()))
    @app.get("/api/device/<ident>/recovery-identity")
    def recovery_identity_preview(ident):
        import os
        if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
            return jsonify(error="Not found"),404
        # Only the installation key transferred during approved recovery
        # can retrieve the original identity.
        return jsonify(devices.recovered_identity(client,ident,token()))

    @app.post("/api/device/<ident>/recovery-request-preview")
    def recovery_request_preview(ident):
        import os
        if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
            return jsonify(error="Not found"),404
        d=body()
        if set(d)!={"seller_id"}:
            raise ValueError("Invalid recovery request")
        # Device credential is verified by the domain function. This route
        # only requests review; it never grants a license or starts a trial.
        return jsonify(devices.request_seller_recovery_preview(client,ident,token(),d["seller_id"])),201

    @app.get("/api/clients/recovery-requests-preview")
    def recovery_requests_preview():
        import os
        if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
            return jsonify(error="Not found"),404
        return jsonify(devices.list_seller_recovery_preview(client,token()))

    @app.post("/api/clients/claim")
    def claim():
        d=body()
        return jsonify(devices.claim(client,token(),d.get("app"),d.get("mac"),d.get("claim_code"),hosted=not bool(os.environ.get("FIRESTORE_EMULATOR_HOST"))))
    @app.post("/api/clients/<ident>/transfer-license-request-preview")
    def transfer_license_request_preview(ident):
        if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
            return jsonify(error="Not found"),404
        data=body()
        if set(data)!={"target_mac","request_id"}:
            raise ValueError("Invalid transfer request")
        return jsonify(devices.transfer_license(client,token(),ident,data["target_mac"],data["request_id"],seller_request_preview=True))

    @app.post("/api/clients/<ident>/transfer-license")
    def transfer_license(ident):
        d=body()
        response=jsonify(devices.transfer_license(client,token(),ident,d.get("target_mac"),d.get("claim_code")))
        response.headers["Cache-Control"]="no-store"
        return response
    @app.post("/api/clients/<ident>/recover-installation")
    def recover_installation(ident):
        d=body()
        if set(d) not in ({"target_mac","claim_code"},{"target_mac","claim_code","reactivation_months"}):
            raise ValueError("Invalid recovery request")
        if "reactivation_months" in d and (type(d["reactivation_months"]) is not int or not 1 <= d["reactivation_months"] <= 12):
            raise ValueError("Invalid reactivation period")
        response=jsonify(devices.recover_installation(client,token(),ident,d.get("target_mac"),d.get("claim_code"),reactivation_months=d.get("reactivation_months")))
        response.headers["Cache-Control"]="no-store"
        return response
    @app.delete("/api/clients/<ident>")
    def archive_client(ident):
        identifier(ident)
        session=token()
        t=int(time.time())
        @firestore.transactional
        def apply(tx):
            actor_id,_=auth.session_actor(client,tx,session,t)
            doc=auth.ref(client,"installations",ident)
            row=doc.get(transaction=tx).to_dict()
            if not row or row.get("owner_id")!=actor_id:
                raise auth.AuthError("Forbidden")
            if row.get("archived_at"):
                return {"ok":True}
            tx.update(doc,{"archived_at":t,"blocked":True,"retired":True})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"client.archive","target_id":ident,"created_at":t})
            return {"ok":True}
        return jsonify(apply(client.transaction()))

    @app.delete("/api/panels/<ident>")
    def archive_panel(ident):
        identifier(ident)
        session=token()
        t=int(time.time())
        @firestore.transactional
        def apply(tx):
            actor_id,actor=auth.session_actor(client,tx,session,t)
            doc=auth.ref(client,"accounts",ident)
            row=doc.get(transaction=tx).to_dict()
            if not row or row.get("parent_id")!=actor_id or row.get("role")=="super_admin":
                raise auth.AuthError("Forbidden")
            if row.get("archived_at"):
                return {"ok":True}
            children=list(client.collection("accounts").where("parent_id","==",ident).limit(1).stream(transaction=tx))
            devices_owned=list(client.collection("installations").where("owner_id","==",ident).limit(1).stream(transaction=tx))
            credits=auth.ref(client,"credit_wallets",ident).get(transaction=tx).to_dict() or {}
            wallet=auth.ref(client,"sim_wallets",ident).get(transaction=tx).to_dict() or {}
            if children or devices_owned or credits.get("balance",0)!=0 or wallet.get("available",0)!=0 or wallet.get("reserved",0)!=0:
                return {"ok":False,"reason":"dependencies"}
            tx.update(doc,{"archived_at":t,"status":"archived","session_epoch":row.get("session_epoch",0)+1})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"panel.archive","target_id":ident,"created_at":t})
            return {"ok":True}
        result=apply(client.transaction())
        return jsonify(result),200 if result["ok"] else 409

    @app.patch("/api/clients/<ident>")
    def blocked(ident):
        d=body()
        return jsonify(devices.set_blocked(client,token(),ident,d.get("blocked")))
    def account_id():
        t=int(time.time())
        session=token()
        @firestore.transactional
        def resolve(tx):
            ident,_=auth.session_actor(client,tx,session,t)
            return ident
        return resolve(client.transaction())
    def identifier(value):
        if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{32}",value):
            raise ValueError("Invalid identifier")
        return value
    @app.get("/api/credits")
    def credits():
        t=int(time.time())
        session=token()
        @firestore.transactional
        def read(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            w=auth.ref(client,"credit_wallets",ident).get(transaction=tx).to_dict() or {}
            return dict(balance=w.get("balance",0),unlimited=has_intrinsic_unlimited_credits(actor["role"],actor) or (w.get("unlimited_until") or 0)>t,unlimited_until=w.get("unlimited_until"),activation_days=365)
        return jsonify(read(client.transaction()))
    @app.get("/api/credits/returns/<ident>")
    @app.post("/api/credits/returns")
    def correct_credit_transfer(ident=None):
        from credit_correction import apply, CorrectionDenied
        data = body() if request.method == "POST" else None
        target = identifier(data.get("target_id") if data is not None else ident)
        session = token()
        @firestore.transactional
        def correct(tx):
            seller, actor = auth.session_actor(client, tx, session, int(time.time()))
            return apply(client, tx, seller, actor, target, data)
        try:
            return jsonify(correct(client.transaction()))
        except CorrectionDenied:
            return jsonify(error="Correction unavailable"),409

    @app.post("/api/credits/transfer")
    def transfer():
        actor=account_id()
        d=body()
        return jsonify(transfer_credits(client,actor,identifier(d.get("target_id")),d.get("quantity"),d.get("request_id"),unit_price_cents=d.get("unit_price_cents")))
    @app.post("/api/subscriptions/<ident>")
    def subscription(ident):
        actor=account_id()
        d=body()
        expiry=d.get("expected_expiry")
        if app.config.get("REQUIRE_RENEWAL_EXPIRY") or "expected_expiry" in d:
            if type(expiry) is not int or expiry <= 0:
                raise ValueError("Reload the customer before renewing")
        return jsonify(grant_monthly_plan(client,actor,identifier(ident),d.get("request_id"),
                                          d.get("monthly_price_cents",0),expected_expiry=expiry))
    @app.post("/api/clients/<ident>/reactivation-preview")
    def reactivation_preview(ident):
        from firestore_reactivation_term import reactivation_term
        identifier(ident)
        session=token()
        data=body()
        if set(data)!={"months"} or type(data["months"]) is not int or not 1 <= data["months"] <= 12:
            raise ValueError("Invalid reactivation period")
        now=int(time.time())
        @firestore.transactional
        def read(tx):
            actor_id,_=auth.session_actor(client,tx,session,now)
            row=auth.ref(client,"installations",ident).get(transaction=tx).to_dict()
            if not row or row.get("owner_id")!=actor_id:
                raise auth.AuthError("Forbidden")
            if row.get("blocked") or row.get("retired") or row.get("archived_at") or row.get("license_kind")!="paid":
                raise ValueError("Paid license unavailable")
            current=row.get("expires_at") or 0
            proposed=max(current,reactivation_term(now,data["months"]))
            return {"preview":True,"months":data["months"],"mac":row["mac"],"current_expires_at":current,"proposed_expires_at":proposed}
        return jsonify(read(client.transaction()))
    @app.post("/api/clients/<ident>/activate")
    def activate(ident):
        actor=account_id()
        d=body()
        result=activate_annual(client,actor,identifier(ident),d.get("request_id"),d.get("sale_cents",0),d.get("cost_cents",0),plan_months=d.get("plan_months"))
        if result.get("ok") and not result.get("replayed"):
            try:
                from founder_android import publish
                publish(client,actor,"activations")
            except Exception as exc:
                app.logger.warning("native_activation_notice_failed type=%s",type(exc).__name__)
        return jsonify(result)
    def scoped_read(fn, finish=jsonify):
        session=token()
        t=int(time.time())
        @firestore.transactional
        def read(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            return fn(tx,ident,actor)
        return finish(read(client.transaction()))
    def descendants(tx,ident,actor):
        # Read only the caller's subtree; never expose password hashes.
        found={}
        queue=[ident] if actor["role"]!="master_revenda" else []
        seen={ident}
        while queue:
            parent=queue.pop()
            for doc in client.collection("accounts").where("parent_id","==",parent).stream(transaction=tx):
                if doc.id in seen:
                    raise auth.AuthError("Invalid hierarchy")
                seen.add(doc.id)
                row=doc.to_dict()
                if row.get("archived_at"):
                    continue
                found[doc.id]={k:row.get(k) for k in ("parent_id","username","role","status","expires_at")}
                if actor["role"] in ("super_admin","chef_master","ultra_master"):
                    found[doc.id].update({k:row.get(k) for k in ("full_name","email","whatsapp","email_verified","mode")})
                    found[doc.id]["email"]=row.get("contact_email") or row.get("email")
                    if parent==ident:
                        found[doc.id]["has_recovery_email"]=bool(row.get("email"))
                found[doc.id]["id"]=doc.id
                queue.append(doc.id)
                if len(seen)>5000:
                    raise ValueError("Panel scope exceeds pilot limit")
        return found
    @app.get("/api/me")
    def profile():
        return scoped_read(lambda tx,ident,actor:{"id":ident,
            "list_settings_available":app.config.get("LIST_SETTINGS_AVAILABLE",True),
            **{k:actor.get(k) for k in ("username","full_name","email","whatsapp","email_verified","role","status","mode","expires_at")}})
    @app.get("/api/panels")
    def panels_list():
        return scoped_read(lambda tx,ident,actor:list(descendants(tx,ident,actor).values()))
    def client_scope(tx,ident,actor,diagnostic_id=None):
        import founder_sale_inbox as sales
        seller=sales.panel_binding(client,tx,ident,actor)
        now=int(time.time())
        col=client.collection("installations")
        # Customer service is a direct-seller responsibility at every tier.
        docs=col.where("owner_id","==",ident).limit(5001).stream(transaction=tx)
        rows=[]
        for doc in docs:
            d=doc.to_dict()
            if d.get("archived_at"):
                continue
            contact=auth.ref(client,"client_contacts",doc.id).get(transaction=tx).to_dict() or {}
            name=contact.get("name","") if contact.get("owner_id")==ident else ""
            rows.append({"id":doc.id,"name":name,**{k:d.get(k) for k in ("app","mac","owner_id","expires_at","blocked","retired","transferred_to","transferred_from","license_kind")}})
            if diagnostic_id==doc.id:
                rows[-1]["recovery_pending"]=bool(d.get("recovery_pending"))
                if d.get("license_kind")=="founder_permanent":
                    rows[-1]["permanent"]=devices.state(d,now)["active"]
            if seller and d.get("app")=="pro" and not d.get("retired"):
                state=devices._hosted_sandbox_test_state(client,tx,doc.id,d,now,devices.state(d,now))
                if state.get("homologation_only"):
                    rows[-1]["test_until"]=state["expires_at"]
            if len(rows)>5000:
                raise ValueError("Client scope exceeds pilot limit")
        return seller,rows

    def unactivated(row):
        return (not any(row.get(k) for k in ("blocked","retired","expires_at","test_until"))
                and row.get("license_kind") in (None,"unknown"))

    def visible_scope(seller,rows):
        if not seller:
            return rows,None
        import founder_mac_view
        try:
            return founder_mac_view.combined(seller,rows),"linked"
        except Exception:
            app.logger.warning("Commercial MAC list unavailable")
            return rows,"unavailable"

    @app.get("/api/clients")
    def clients_list():
        archived=request.args.get("archived")=="1"
        def read(tx,ident,actor):
            seller,rows=client_scope(tx,ident,actor)
            prefs=client.collection("mac_list_exclusions").where("owner_id","==",ident)
            hidden={doc.to_dict()["client_id"] for doc in prefs.stream(transaction=tx)}
            return seller,rows,hidden
        def finish(result):
            seller,rows,hidden=result
            rows,status=visible_scope(seller,rows)
            # Paid, trial and uncertain records always stay in the main list.
            response=jsonify([r for r in rows if archived == (
                status!="unavailable" and r["id"] in hidden and unactivated(r))])
            if status:
                response.headers["X-Commercial-Macs"]=status
            return response
        return scoped_read(read,finish)

    @app.get("/api/clients/<client_id>/diagnosis")
    def client_diagnosis(client_id):
        import founder_mac_view
        def finish(result):
            seller,rows=result
            if seller:
                try:
                    row=founder_mac_view.diagnose(seller,rows,client_id)
                except Exception:
                    return jsonify(error="Incomplete diagnosis"),503
            else:
                row=next((r for r in rows if r["id"]==client_id),None)
            if not row:
                raise auth.AuthError("Forbidden")
            fields=("app","mac","license_kind","blocked","retired","expires_at","test_until",
                    "portal_requested_at","commercial","recovery_pending","payment","permanent")
            response=jsonify(checked_at=int(time.time()),**{k:row[k] for k in fields if k in row})
            response.headers["Cache-Control"]="no-store"
            return response
        return scoped_read(lambda tx,ident,actor:client_scope(tx,ident,actor,client_id),finish)

    @app.post("/api/clients/<client_id>/visibility")
    def client_visibility(client_id):
        hidden=body().get("hidden")
        if type(hidden) is not bool:
            raise ValueError("Expected hidden flag")
        def apply(tx,ident,actor):
            rows,status=visible_scope(*client_scope(tx,ident,actor))
            if status=="unavailable":
                raise ValueError("Incomplete MAC list")
            row=next((r for r in rows if r["id"]==client_id),None)
            if not row:
                raise auth.AuthError("Forbidden")
            if hidden and not unactivated(row):
                raise ValueError("MAC is not eligible")
            pref=auth.ref(client,"mac_list_exclusions",auth.digest(ident+":"+client_id))
            if hidden:
                tx.set(pref,{"owner_id":ident,"client_id":client_id,"created_at":int(time.time())})
            else:
                tx.delete(pref)
            return {"ok":True}
        return scoped_read(apply)
    @app.route("/api/clients/<client_id>/contact",methods=["GET","PUT"])
    def client_contact(client_id):
        identifier(client_id)
        session=token()
        t=int(time.time())
        payload=body() if request.method=="PUT" else None
        if payload is not None:
            name=payload.get("name","")
            whatsapp=payload.get("whatsapp","")
            notes=payload.get("notes","")
            if not isinstance(name,str) or len(name)>120 or not isinstance(notes,str) or len(notes)>2000 or not isinstance(whatsapp,str) or (whatsapp and not re.fullmatch(r"\+?[0-9]{10,15}",whatsapp)):
                raise ValueError("Invalid contact")
        @firestore.transactional
        def apply(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            device=auth.ref(client,"installations",client_id).get(transaction=tx).to_dict()
            # Contact records are private to the current direct seller.
            if not device or device.get("owner_id")!=ident:
                raise auth.AuthError("Forbidden")
            if device.get("retired") and payload is not None:
                raise ValueError("Retired installation cannot be edited")
            doc=auth.ref(client,"client_contacts",client_id)
            if payload is None:
                row=doc.get(transaction=tx).to_dict() or {}
                if row.get("owner_id")!=ident:
                    row={}
                return {k:row.get(k,"") for k in ("name","whatsapp","notes")}
            row={"owner_id":ident,"name":name.strip(),"whatsapp":whatsapp,"notes":notes.strip(),"updated_at":t}
            tx.set(doc,row)
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"client.contact.update","target_id":client_id,"created_at":t})
            return {k:row[k] for k in ("name","whatsapp","notes")}
        response=jsonify(apply(client.transaction()))
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/api/credits/history")
    def history():
        def read(tx,ident,actor):
            rows={}
            for field in ("actor_id","source_id","destination_id"):
                query=client.collection("credit_events").where(field,"==",ident).limit(5001)
                for count,doc in enumerate(query.stream(transaction=tx),1):
                    if count>5000:
                        raise ValueError("Credit history scope exceeds pilot limit")
                    d=doc.to_dict()
                    rows[doc.id]={"id":doc.id,**{k:d.get(k) for k in ("actor_id","source_id","destination_id","installation_id","quantity","action","created_at")}}
            return sorted(rows.values(),key=lambda d:d.get("created_at") or 0,reverse=True)[:500]
        return scoped_read(read)
    @app.get("/api/finance")
    def finance():
        if request.args.get("commercial")=="1":
            from founder_sale_inbox import panel_binding
            from founder_finance import report, founder_balance
            view=request.args.get("view")
            def finish(seller):
                if not seller:
                    return jsonify(error="Unavailable"),403
                try:
                    if view=="mercadopago":
                        from mp_finance import report as mp_report
                        result=mp_report(seller)
                    elif view=="sync":
                        from founder_wallet_sync import snapshot
                        result=snapshot(seller)
                    elif view=="balance":
                        result=founder_balance(seller)
                    elif view=="receipts":
                        result=report(seller,receipts_only=True)
                    else:
                        result=report(seller)
                    response=jsonify(result)
                    response.headers["Cache-Control"]="private, no-store"
                    return response
                except Exception as exc:
                    cause=exc.__context__
                    app.logger.warning("Finance %s unavailable (%s/%s) status=%s",
                        view if view in ("balance","receipts") else "statement",type(exc).__name__,
                        type(cause).__name__,getattr(cause,"code",None) if type(getattr(cause,"code",None)) is int else "-")
                    return jsonify(error="Reconciliation pending"),503
            if view in ("balance","sync"):
                from founder_sale_inbox import binding, pinned
                return scoped_read(lambda tx,ident,actor:binding(ident,actor) if pinned(client,ident,tx) else None,finish)
            return scoped_read(lambda tx,ident,actor:panel_binding(client,tx,ident,actor),finish)
        def read(tx,ident,actor):
            count=revenue=cost=0
            from datetime import datetime, timedelta, timezone
            local=timezone(timedelta(hours=-3))
            today=datetime.now(local).date()
            days={(today-timedelta(days=i)).isoformat():{"count":0,"revenue_cents":0,"margin_cents":0} for i in range(6,-1,-1)}
            for doc in client.collection("activation_sales").where("seller_id","==",ident).limit(5001).stream(transaction=tx):
                d=doc.to_dict()
                count+=1
                if count>5000:
                    raise ValueError("Finance scope exceeds pilot limit")
                revenue+=d.get("sale_cents",0)
                cost+=d.get("cost_cents",0)
                stamp=d.get("created_at")
                if isinstance(stamp,(int,float)) and 0<stamp<253402214400:
                    day=datetime.fromtimestamp(stamp,local).date().isoformat()
                    if day in days:
                        days[day]["count"]+=1
                        days[day]["revenue_cents"]+=d.get("sale_cents",0)
                        days[day]["margin_cents"]+=d.get("sale_cents",0)-d.get("cost_cents",0)
            return dict(activations=count,revenue_cents=revenue,cost_cents=cost,gross_margin_cents=revenue-cost,manual_values=True,activation_days=[{"date":day,**value} for day,value in days.items()])
        return scoped_read(read)
    @app.get("/api/finance/receipts")
    def activation_receipts():
        def read(tx,ident,actor):
            rows=[]
            query=client.collection("activation_sales").where("seller_id","==",ident).limit(5001)
            for doc in query.stream(transaction=tx):
                if len(rows)>=5000:
                    raise ValueError("Receipt scope exceeds pilot limit")
                sale=doc.to_dict()
                event=auth.ref(client,"credit_events",doc.id).get(transaction=tx).to_dict()
                if not event or event.get("actor_id")!=ident or event.get("action")!="activation" or event.get("installation_id")!=sale.get("installation_id"):
                    raise ValueError("Invalid activation record")
                from firestore_devices import MAC_LICENSE_PLANS
                months = event.get("plan_months")
                if months is None:
                    days = event.get("duration_days", 365)
                    if type(days) is not int or days != 365:
                        raise ValueError("Invalid legacy activation duration")
                else:
                    if type(months) is not int or months not in MAC_LICENSE_PLANS:
                        raise ValueError("Invalid activation plan")
                    days = MAC_LICENSE_PLANS[months][0]
                    if (type(event.get("duration_days")) is not int
                            or event["duration_days"] != days
                            or sale.get("plan_months") != months
                            or sale.get("duration_days") != days):
                        raise ValueError("Inconsistent activation receipt duration")
                rows.append({"receipt_id":doc.id,"installation_id":event["installation_id"],"issued_at":event["created_at"],"expires_at":event["expires_at"],"added_days":days,"recorded_amount_cents":sale["sale_cents"],"bank_payment_verified":False})
            return sorted(rows,key=lambda row:(row["issued_at"],row["receipt_id"]),reverse=True)
        response=scoped_read(read)
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/api/support")
    def support_list():
        def read(tx,ident,actor):
            rows={}
            for field in ("requester_id","recipient_id"):
                for doc in client.collection("support_tickets").where(field,"==",ident).limit(501).stream(transaction=tx):
                    rows[doc.id]={"id":doc.id,**doc.to_dict()}
            if len(rows)>500:
                raise ValueError("Support scope exceeds pilot limit")
            return sorted(rows.values(),key=lambda row:row["updated_at"],reverse=True)
        response=scoped_read(read)
        response.headers["Cache-Control"]="no-store"
        return response
    @app.post("/api/support")
    def support_create():
        data=body()
        subject=data.get("subject")
        message=data.get("message")
        if not isinstance(subject,str) or not 1<=len(subject.strip())<=120 or not isinstance(message,str) or not 1<=len(message.strip())<=2000:
            raise ValueError("Invalid ticket")
        session=token()
        t=int(time.time())
        ticket_id=uuid.uuid4().hex
        @firestore.transactional
        def write(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            parent=actor.get("parent_id")
            if not parent:
                raise auth.AuthError("No superior support account")
            row={"requester_id":ident,"recipient_id":parent,"subject":subject.strip(),"message":message.strip(),"reply":"","status":"open","created_at":t,"updated_at":t}
            tx.create(auth.ref(client,"support_tickets",ticket_id),row)
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"support.create","target_id":ticket_id,"created_at":t})
            return {"id":ticket_id,"status":"open"}
        return jsonify(write(client.transaction())),201
    @app.patch("/api/support/<ticket_id>")
    def support_reply(ticket_id):
        identifier(ticket_id)
        data=body()
        reply=data.get("reply")
        status=data.get("status")
        if not isinstance(reply,str) or not 1<=len(reply.strip())<=2000 or status not in ("answered","closed"):
            raise ValueError("Invalid reply")
        session=token()
        t=int(time.time())
        @firestore.transactional
        def write(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            doc=auth.ref(client,"support_tickets",ticket_id)
            row=doc.get(transaction=tx).to_dict()
            if not row or row.get("recipient_id")!=ident:
                raise auth.AuthError("Forbidden")
            if row.get("status")!="open":
                raise ValueError("Ticket already answered")
            tx.update(doc,{"reply":reply.strip(),"status":status,"updated_at":t})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"support.reply","target_id":ticket_id,"created_at":t})
            return {"id":ticket_id,"status":status}
        return jsonify(write(client.transaction()))
    @app.get("/api/session/history")
    def session_history():
        def read(tx,ident,actor):
            rows=[]
            query=client.collection("audit_events").where("actor_id","==",ident).where("action","==","session.login").order_by("created_at",direction=firestore.Query.DESCENDING).limit(100)
            for doc in query.stream(transaction=tx):
                row=doc.to_dict()
                rows.append({"created_at":row["created_at"],"action":"session.login"})
            return rows
        response=scoped_read(read)
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/api/iptv/supplier-draft")
    @app.get("/api/streaming/supplier-draft")
    def streaming_supplier_read():
        from firestore_streaming_supplier import read_draft
        return jsonify(read_draft(client,token()))
    @app.put("/api/iptv/supplier-draft")
    @app.put("/api/streaming/supplier-draft")
    def streaming_supplier_write():
        from firestore_streaming_supplier import save_draft
        d=body()
        if set(d)!={"name"}:
            raise ValueError("Only supplier name is supported")
        return jsonify(save_draft(client,token(),d.get("name")))
    @app.get("/api/iptv/offer")
    @app.get("/api/streaming/offer")
    def streaming_offer_read():
        from firestore_streaming_offer import read_offer
        return jsonify(read_offer(client,token()))
    @app.put("/api/iptv/offer")
    @app.put("/api/streaming/offer")
    def streaming_offer_write():
        from firestore_streaming_offer import save_offer
        d=body()
        return jsonify(save_offer(client,token(),d.get("enabled"),d.get("monthly_price_cents"),d.get("support_whatsapp")))
    @app.get("/api/device/<ident>/iptv-offer")
    @app.get("/api/device/<ident>/streaming-offer")
    def streaming_device_offer(ident):
        from firestore_streaming_offer import device_offer
        return jsonify(device_offer(client,ident,token()))
    @app.get("/api/device/portal-config")
    def device_portal_config():
        # Expose only the founder-configured public activation URL.
        row=auth.ref(client,"config","portal_url").get().to_dict() or {}
        import os
        preview = bool(os.environ.get("FIRESTORE_EMULATOR_HOST") and client.project.startswith("demo-"))
        return jsonify(portal_url=row.get("value",""), seller_recovery_preview_enabled=preview)
    @app.get("/api/config")
    def config():
        def read(tx,ident,actor):
            d=auth.ref(client,"config","portal_url").get(transaction=tx).to_dict() or {}
            import os
            return {"portal_url":d.get("value",""),"seller_recovery_preview_enabled":bool(os.environ.get("FIRESTORE_EMULATOR_HOST") and client.project.startswith("demo-"))}
        return scoped_read(read)
    @app.put("/api/admin/config")
    def config_save():
        session=token()
        value=body().get("portal_url")
        if not isinstance(value,str) or not value or len(value)>2048 or any(c.isspace() or ord(c)<32 for c in value):
            raise ValueError("Invalid portal URL")
        parsed=urlsplit(value)
        if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
            raise ValueError("HTTPS URL required")
        t=int(time.time())
        @firestore.transactional
        def write(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            if actor["role"]!="super_admin":
                raise auth.AuthError("Founder only")
            tx.set(auth.ref(client,"config","portal_url"),{"value":value,"updated_at":t})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"portal.configure","target_id":"portal_url","created_at":t})
            return {"portal_url":value}
        return jsonify(write(client.transaction()))
    @app.get("/api/storefront")
    def storefront_self():
        return scoped_read(lambda tx,ident,actor: auth.ref(client,"seller_profiles",ident).get(transaction=tx).to_dict())
    @app.put("/api/storefront")
    def storefront_save():
        d=body()
        name=d.get("display_name")
        price=d.get("annual_price_cents")
        enabled=d.get("enabled")
        if not isinstance(name,str) or not 1<=len(name.strip())<=100 or type(price) is not int or not 1<=price<=10000000 or type(enabled) is not bool:
            raise ValueError("Invalid storefront")
        session=token()
        t=int(time.time())
        candidate=secrets.token_urlsafe(18)
        @firestore.transactional
        def write(tx):
            ident,_=auth.session_actor(client,tx,session,t)
            doc=auth.ref(client,"seller_profiles",ident)
            old=doc.get(transaction=tx).to_dict() or {}
            public_id=old.get("public_id") or candidate
            index=auth.ref(client,"storefront_ids",public_id)
            existing=index.get(transaction=tx).to_dict()
            if existing and existing.get("seller_id")!=ident:
                raise ValueError("Public identifier collision; retry")
            row={"public_id":public_id,"display_name":name.strip(),"annual_price_cents":price,"enabled":enabled,"updated_at":t}
            if not existing:
                tx.create(index,{"seller_id":ident})
            tx.set(doc,row)
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"storefront.update","target_id":ident,"created_at":t})
            return row
        return jsonify(write(client.transaction()))
    @app.get("/api/storefront/pix-settings")
    def pix_settings():
        def read(tx,ident,actor):
            row=auth.ref(client,"seller_pix_settings",ident).get(transaction=tx).to_dict() or {}
            return {"configured":bool(row.get("key")), "key_type":row.get("key_type",""), "holder":row.get("holder",""), "city":row.get("city","")}
        response=scoped_read(read)
        response.headers["Cache-Control"]="no-store"
        return response
    @app.put("/api/storefront/pix-settings")
    def pix_settings_save():
        session=token()
        d=body()
        kind=d.get("key_type")
        key=d.get("key")
        holder=d.get("holder")
        city=d.get("city")
        patterns={"cpf":r"[0-9]{11}","cnpj":r"[0-9]{14}","phone":r"\+55[0-9]{10,11}","email":r"[^\s@]+@[^\s@]+\.[^\s@]+","random":r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}"}
        if not isinstance(kind,str) or kind not in patterns or not isinstance(key,str) or len(key)>77 or not re.fullmatch(patterns[kind],key):
            raise ValueError("Invalid PIX key format")
        if not all(isinstance(v,str) and 1<=len(v.strip())<=limit and not any(ord(ch)<32 for ch in v) for v,limit in ((holder,25),(city,15))):
            raise ValueError("Invalid recipient")
        t=int(time.time())
        @firestore.transactional
        def write(tx):
            ident,_=auth.session_actor(client,tx,session,t)
            tx.set(auth.ref(client,"seller_pix_settings",ident),{"key_type":kind,"key":key,"holder":holder.strip(),"city":city.strip(),"updated_at":t})
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"storefront.pix_settings.update","target_id":ident,"created_at":t})
            return {"configured":True,"key_type":kind,"holder":holder.strip(),"city":city.strip()}
        response=jsonify(write(client.transaction()))
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/api/storefront/pix-preview")
    def pix_preview():
        # Authenticated format preview only. Never produce a payable code in the pilot.
        from firestore_pix import build_pix
        def read(tx,ident,actor):
            row=auth.ref(client,"seller_profiles",ident).get(transaction=tx).to_dict() or {}
            settings=auth.ref(client,"seller_pix_settings",ident).get(transaction=tx).to_dict() or {}
            if not settings.get("key") or row.get("enabled") is not True:
                raise ValueError("Configure PIX and publish the offer first")
            # Validate actual stored configuration without returning the key or payload.
            build_pix(settings["key"],settings["holder"],settings["city"],row["annual_price_cents"])
            return {"format_valid":True,"amount_cents":row["annual_price_cents"],"payment_available":False,"mode":"preview"}
        response=scoped_read(read)
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/api/storefront/<public_id>")
    def storefront_public(public_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{24}",public_id):
            raise ValueError("Invalid storefront")
        @firestore.transactional
        def read(tx):
            index=auth.ref(client,"storefront_ids",public_id).get(transaction=tx).to_dict()
            if not index:
                return None
            ident=index["seller_id"]
            auth.account_chain(client,tx,ident,int(time.time()))
            row=auth.ref(client,"seller_profiles",ident).get(transaction=tx).to_dict()
            if not row or row.get("public_id")!=public_id or row.get("enabled") is not True:
                return None
            return {"display_name":row["display_name"],"annual_price_cents":row["annual_price_cents"],"duration_days":365,"payment_available":False}
        result=read(client.transaction())
        return (jsonify(result),200) if result else (jsonify(error="Offer unavailable"),404)
    @app.get("/api/storefront/qr")
    def storefront_qr():
        session=token()
        @firestore.transactional
        def read(tx):
            ident,_=auth.session_actor(client,tx,session,int(time.time()))
            row=auth.ref(client,"seller_profiles",ident).get(transaction=tx).to_dict() or {}
            config=auth.ref(client,"config","portal_url").get(transaction=tx).to_dict() or {}
            public_id=row.get("public_id","")
            if row.get("enabled") is not True or not re.fullmatch(r"[A-Za-z0-9_-]{24}",public_id):
                raise ValueError("Publish the offer first")
            parsed=urlsplit(config.get("value",""))
            if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError("Configure the official portal first")
            return "https://"+parsed.netloc+"/venda/"+public_id
        target=read(client.transaction())
        import qrcode
        from io import BytesIO
        from flask import send_file
        image=qrcode.make(target)
        buf=BytesIO()
        image.save(buf,format="PNG")
        buf.seek(0)
        response=send_file(buf,mimetype="image/png",download_name="iveplay-portal.png")
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/venda/<public_id>")
    def storefront_page(public_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{24}",public_id):
            return jsonify(error="Offer unavailable"),404
        response=app.send_static_file("storefront.html")
        response.headers["Cache-Control"]="no-store"
        return response
    @app.get("/admin")
    def admin_page():
        response=app.send_static_file("admin.html")
        response.headers["Cache-Control"]="private, no-store"
        return response
    @app.get("/")
    def portal_page():
        return app.send_static_file("portal.html")
    @app.post("/api/referrals")
    def referrals():
        return jsonify(get_or_create_code(client,token()))
    @app.get("/api/referrals/<code>/<product>")
    def referral_lookup(code,product):
        result=resolve_referral(client,code,product)
        return jsonify(code=result["code"],app=result["app"])
    @app.get("/d/<code>/<product>")
    def referral_storefront(code,product):
        @firestore.transactional
        def read(tx):
            result=resolve_in_transaction(client,tx,code,product,int(time.time()))
            ident=result["seller_id"]
            row=auth.ref(client,"seller_profiles",ident).get(transaction=tx).to_dict()
            if not row or row.get("enabled") is not True:
                return None
            public_id=row.get("public_id","")
            if not re.fullmatch(r"[A-Za-z0-9_-]{24}",public_id):
                return None
            index=auth.ref(client,"storefront_ids",public_id).get(transaction=tx).to_dict()
            if not index or index.get("seller_id")!=ident:
                return None
            return public_id
        public_id=read(client.transaction())
        if not public_id:
            return jsonify(error="Offer unavailable"),404
        response=redirect("/venda/"+public_id+"?"+urlencode({"app":product,"ref":code}),code=302)
        response.headers["Cache-Control"]="no-store"
        return response
    # Operational settings are stored separately from catalog metadata.
    # Pilot only: maintenance and minimum version are advisory until clients enforce them.
    @app.put("/api/admin/operations/<target>")
    def operations_save(target):
        if target not in ("panels","original","pro","ultra_hd","premium"):
            raise ValueError("Invalid target")
        data=body()
        maintenance=data.get("maintenance",False)
        message=data.get("message","")
        version=data.get("minimum_version","")
        if type(maintenance) is not bool or not isinstance(message,str) or len(message)>1000 or not isinstance(version,str) or (version and not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}",version)) or len(version)>40:
            raise ValueError("Invalid settings")
        if target=="panels" and version:
            raise ValueError("Panel version unsupported")
        session=token()
        t=int(time.time())
        @firestore.transactional
        def write(tx):
            ident,actor=auth.session_actor(client,tx,session,t)
            if actor["role"]!="super_admin":
                raise auth.AuthError("Founder only")
            row={"target":target,"maintenance":maintenance,"message":message.strip(),"minimum_version":version,"updated_at":t}
            tx.set(auth.ref(client,"operational_settings",target),row)
            tx.create(auth.ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"operations.configure","target_id":target,"created_at":t})
            return row
        return jsonify(write(client.transaction()))
    @app.get("/api/operations")
    def operations_read():
        def read(tx,ident,actor):
            rows=[]
            for target in ("panels","original","pro","ultra_hd","premium"):
                row=auth.ref(client,"operational_settings",target).get(transaction=tx).to_dict()
                if row:
                    rows.append({k:row[k] for k in ("target","maintenance","message","minimum_version","updated_at")})
            return {"settings":rows,"enforcement_enabled":False}
        response=scoped_read(read)
        response.headers["Cache-Control"]="no-store"
        return response
    @app.post("/api/panel-sale/offers")
    def panel_sale_offer_create():
        from firestore_panel_sale_offer import create_offer
        d = body()
        out = create_offer(client, token(), d.get("role"), d.get("mode"),
                           d.get("days"), d.get("price_cents"))
        response = jsonify(out)
        response.headers["Cache-Control"] = "no-store"
        return response, 201

    @app.get("/api/panel-sale/offers")
    def panel_sale_offers_list():
        from firestore_panel_sale_offer import list_seller_offers
        response = jsonify(list_seller_offers(client, token()))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/panel-sale/offers/<offer_id>/deactivate")
    def panel_sale_offer_deactivate(offer_id):
        from firestore_panel_sale_offer import deactivate_offer
        if body() != {}:
            raise ValueError("Invalid deactivation fields")
        response = jsonify(deactivate_offer(client, token(), offer_id))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/panel-sale/<offer_id>")
    def panel_sale_page(offer_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{32}", offer_id):
            return "", 404
        from firestore_panel_sale_offer import offer_collection
        offer_collection(client)
        response = app.send_static_file("panel-sale.html")
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'none'; base-uri 'none'"
        return response

    @app.get("/api/panel-sale/offers/<offer_id>")
    def panel_sale_offer_public(offer_id):
        from firestore_panel_sale_offer import public_offer
        offer = public_offer(client, offer_id)
        if offer.get("preview_only") is True:
            from asaas_hosted_panel_preview import public_view
            from asaas_payment_reconciliation import ReconciliationError
            try:
                preview = public_view(client,offer)
                if preview is not None:
                    offer["hosted_sandbox"]=preview
                if os.environ.get("IVEPLAY_HOSTED_BUYER_PIX_ENABLED")=="yes":
                    from asaas_hosted_panel_preview import config as hosted_config
                    hosted_config(client)
                    offer["hosted_buyer_pix_available"]=500<=offer["price_cents"]<=10000
                    offer["hosted_buyer_login_available"]=os.environ.get("IVEPLAY_HOSTED_BUYER_LOGIN_ENABLED")=="yes" and offer["hosted_buyer_pix_available"]
            except (RuntimeError,ReconciliationError):
                pass
        from asaas_panel_sale_checkout import configuration
        from asaas_payment_reconciliation import ReconciliationError
        try:
            configuration(client)
        except (RuntimeError, ReconciliationError):
            pass
        else:
            offer["sandbox_pix_available"] = 500 <= offer["price_cents"] <= 100000
        response = jsonify(offer)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/panel-sale/offers/<offer_id>/hosted-sandbox")
    def panel_sale_hosted_sandbox(offer_id):
        from asaas_hosted_panel_preview import operate
        from asaas_payment_reconciliation import ReconciliationError
        d=body()
        if set(d)!={"action","confirm"} or d["confirm"]!="SANDBOX_ONLY" or d["action"] not in ("prepare","refresh"):
            raise ValueError("Explicit Sandbox action required")
        try:
            result=operate(client,token(),offer_id,d["action"])
        except ReconciliationError:
            return jsonify(error="Sandbox charge unavailable; refresh same offer"),409
        response=jsonify(result)
        response.headers["Cache-Control"]="no-store"
        return response

    @app.post("/api/panel-sale/orders")
    def panel_sale_order_create():
        from firestore_panel_sale_order import create_order
        d = body()
        if set(d) != {"offer_id", "request_id"}:
            raise ValueError("Invalid order fields")
        response = jsonify(create_order(client, d["offer_id"], d["request_id"]))
        response.headers["Cache-Control"] = "no-store"
        return response, 201

    @app.post("/api/panel-sale/registrations")
    def panel_sale_registration_stage():
        from firestore_panel_sale_registration import stage_registration
        d = body()
        fields = ("offer_id", "request_id", "full_name", "email", "whatsapp",
                  "username", "password", "confirm_password")
        if set(d) != set(fields):
            raise ValueError("Invalid registration fields")
        response = jsonify(stage_registration(client, *(d.get(k) for k in fields)))
        response.headers["Cache-Control"] = "no-store"
        return response, 201

    @app.post("/api/panel-sale/charges")
    def panel_sale_charge_prepare():
        from firestore_panel_sale_charge import prepare_charge
        d = body()
        if set(d) != {"offer_id", "request_id"}:
            raise ValueError("Invalid charge fields")
        response = jsonify(prepare_charge(client, d["offer_id"], d["request_id"]))
        response.headers["Cache-Control"] = "no-store"
        return response, 201

    @app.post("/api/panel-sale/sandbox-<action>")
    def panel_sale_sandbox(action):
        from asaas_panel_sale_checkout import (
            configuration, create_panel_sandbox_charge, read_panel_sandbox_payment,
            complete_panel_sandbox_checkout,
        )
        from asaas_payment_reconciliation import ReconciliationError
        if action not in ("charge", "qr", "status", "complete"):
            return jsonify(error="Not found"), 404
        try:
            configuration(client)
        except (RuntimeError, ReconciliationError):
            return jsonify(error="Sandbox checkout unavailable"), 404
        d = body()
        if set(d) != {"offer_id", "request_id"}:
            raise ValueError("Invalid checkout fields")
        try:
            if action == "charge":
                result = create_panel_sandbox_charge(client, **d)
            elif action == "complete":
                result = complete_panel_sandbox_checkout(client, **d)
            else:
                result = read_panel_sandbox_payment(client, **d, qr=action == "qr")
        except ReconciliationError:
            return jsonify(error="Sandbox checkout requires verification"), 409
        return jsonify(result), 201 if action == "charge" else 200


    @app.post("/api/panel-sale/charge-status")
    def panel_sale_charge_status():
        from firestore_panel_sale_charge import charge_status
        d = body()
        if set(d) != {"offer_id", "request_id"}:
            raise ValueError("Invalid status fields")
        response = jsonify(charge_status(client, d["offer_id"], d["request_id"]))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/panel-sale/sandbox-email-demo")
    def panel_sale_sandbox_email_demo():
        # Explicit simulation only, never email ownership verification in a real database.
        from asaas_panel_sale_checkout import configuration, _order_id
        from asaas_payment_reconciliation import ReconciliationError
        from firestore_panel_sale_email import issue_fixture_verification, verify_fixture_email
        from firestore_panel_sale_confirmation import valid_panel_payment_evidence
        try:
            configuration(client)
        except (RuntimeError, ReconciliationError):
            return jsonify(error="Sandbox checkout unavailable"), 404
        d = body()
        if set(d) != {"offer_id", "request_id", "confirm"} or d["confirm"] != "SIMULATE_EMAIL":
            raise ValueError("Explicit simulation required")
        oid = _order_id(d["offer_id"], d["request_id"])
        @firestore.transactional
        def read(tx):
            order = auth.ref(client,"sim_panel_sale_orders",oid).get(transaction=tx).to_dict() or {}
            fulfillment = auth.ref(client,"sim_panel_sale_fulfillments",oid).get(transaction=tx).to_dict() or {}
            event_id = fulfillment.get("event_id_hash")
            if not isinstance(event_id,str) or not re.fullmatch(r"[a-f0-9]{64}",event_id):
                raise auth.AuthError("Payment unavailable")
            event = auth.ref(client,"sim_panel_sale_payment_events",event_id).get(transaction=tx).to_dict() or {}
            if (order.get("offer_id")!=d["offer_id"] or order.get("status")!="paid_simulation"
                    or order.get("payment_enabled") is not False or event.get("order_id")!=oid
                    or event.get("source")!="verified_asaas_sandbox"
                    or not valid_panel_payment_evidence(client,tx,order,event)):
                raise auth.AuthError("Payment unavailable")
            return order
        order = read(client.transaction())
        if order.get("fulfillment_status")!="active_simulation":
            verification = issue_fixture_verification(client,oid)
            verify_fixture_email(client,verification["account_id"],verification["verification_code"])
        from firestore_panel_sale_charge import charge_status
        state = charge_status(client,d["offer_id"],d["request_id"])
        if state.get("status")!="active_simulation":
            raise auth.AuthError("Panel unavailable")
        return jsonify(**state,environment="sandbox",email_delivery="disabled",
                       email_verification_simulated=True,role=order["role"])

    @app.post("/api/panel-sale/receipt")
    def panel_sale_receipt():
        from firestore_panel_sale_receipt import purchase_receipt
        d = body()
        if set(d) != {"offer_id", "request_id"}:
            raise ValueError("Invalid receipt fields")
        response = jsonify(purchase_receipt(client, d["offer_id"], d["request_id"]))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/panel-sale/orders")
    def panel_sale_orders_list():
        from firestore_panel_sale_management import list_seller_orders
        response = jsonify(list_seller_orders(client, token()))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/wallet")
    def wallet():
        from firestore_wallet_access import wallet_summary
        response = jsonify(wallet_summary(client, token()))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/wallet/withdrawals")
    def wallet_withdrawal():
        from firestore_wallet_access import request_withdrawal
        data = body()
        response = jsonify(request_withdrawal(client, token(), data.get("request_id"), data.get("amount_cents")))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/wallet/history")
    def wallet_history():
        from firestore_wallet_access import wallet_history as read_history
        response = jsonify(read_history(client, token()))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/apps")
    def catalog():
        return jsonify(list_apps(client,token(),releases=app.config.get("IVEPLAY_CATALOG_RELEASES",False)))
    @app.get("/api/admin/apps")
    def admin_catalog():
        return jsonify(list_apps(client,token(),admin=True,releases=app.config.get("IVEPLAY_CATALOG_RELEASES",False)))
    @app.put("/api/admin/apps/<ident>")
    def catalog_save(ident):
        return jsonify(save_app(client,token(),ident,body()))
    return app

def emulator_app():
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Emulator required; production deployment disabled")
    project=os.environ.get("GOOGLE_CLOUD_PROJECT","demo-iveplay")
    if not project.startswith("demo-"):
        raise RuntimeError("Use a disposable demo project")
    return create_app(firestore.Client(project=project))
