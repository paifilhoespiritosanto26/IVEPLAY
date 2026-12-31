"""Restricted administrative homologation factory; never a production payment API."""
import os
from flask import jsonify, request
from firestore_private_preflight import verify_private_database
from firestore_api_pilot import create_app

# Exact rule and method pairs. No device enrollment, payment, withdrawal,
# supplier credentials, public sales or unrestricted activation routes.
PANEL_RULES = {
    "/api/founder/sigma/balance": {"GET"},
    "/api/founder/sigma/packages": {"GET"},
    "/api/founder/sigma/issue": {"POST"},
    "/streaming": {"GET"},
    "/api/streaming/request": {"POST"},
    "/api/streaming/mobile": {"POST"},
    "/api/streaming/desk": {"POST"},
    "/api/wallet/mercadopago": {"GET","POST"},
    "/oauth/mercadopago/callback": {"GET"},
    "/health": {"GET"},
    "/api/founder/rescue": {"GET"},
    "/api/founder/rescue/history": {"GET"},
    "/health/monitor": {"GET"},
    "/avisos-celular": {"GET"},
    "/api/notifications/android": {"POST"},
    "/api/notifications/status": {"GET"},
    "/api/notifications/verify": {"POST"},
    "/api/founder/android": {"POST"},
    "/api/founder/android/events": {"GET"},
    "/api/founder/notifications/status": {"GET"},
    "/api/founder/notifications/verify": {"POST"},
    "/api/clients/reseller-code": {"POST"},
    "/iveplay-info": {"GET"},
    "/privacy": {"GET"},
    "/terms": {"GET"},
    "/admin": {"GET"},
    "/api/wallet/founder-pix": {"POST"},
    "/api/wallet/destination": {"GET","PUT"},
    "/api/login": {"POST"},
    "/api/panel-enrollment": {"POST"},
    "/api/founder/email-recovery": {"POST"},
    "/api/founder/setup": {"POST"},
    "/api/logout": {"POST"},
    "/api/session/resume": {"POST"},
    "/api/me": {"GET"},
    "/api/subscriptions/<ident>": {"POST"},
    "/api/panels": {"GET", "POST"},
    "/api/panel-invites": {"POST"},
    "/api/panels/<ident>": {"PATCH", "DELETE"},
    "/api/panels/<ident>/reset-password": {"POST"},
    "/api/panels/<ident>/access-code": {"POST"},
    "/api/session/recover-panel": {"POST"},
    "/api/panels/<ident>/contact": {"PUT"},
    "/api/panels/<ident>/expiry-notice": {"POST"},
    "/api/clients": {"GET"},
    "/api/clients/<client_id>/diagnosis": {"GET"},
    "/api/clients/<client_id>/visibility": {"POST"},
    "/api/clients/<ident>": {"DELETE"},
    "/api/clients/<ident>/reactivation-preview": {"POST"},
    "/api/clients/<client_id>/contact": {"GET", "PUT"},
    "/instalar": {"GET"},
    "/apps/<filename>": {"GET"},
    "/api/apps": {"GET"},
    "/api/admin/apps": {"GET"},
    "/api/admin/apps/<ident>": {"PUT"},
    "/api/credits": {"GET"},
    "/api/credits/history": {"GET"},
    "/api/credits/returns/<ident>": {"GET"},
    "/api/credits/returns": {"POST"},
    "/api/credits/transfer": {"POST"},
    "/api/finance": {"GET"},
    "/api/finance/receipts": {"GET"},
    # Authenticated own-store settings only; no public checkout or payment routes.
    "/api/storefront": {"GET", "PUT"},
    # Manual PIX settings are retired. Only the authenticated Mercado Pago wallet is exposed.
    # The underlying handler requires an authenticated super_admin.
    "/api/admin/config": {"PUT"},
    "/api/session/history": {"GET"},
    "/api/session/change-password": {"POST"},
    "/api/session/revoke-all": {"POST"},
    "/api/config": {"GET"},
    "/api/operations": {"GET"},
    "/api/founder/foguetinho/test": {"POST"},
    "/api/founder/asaas/test": {"POST"},
    "/api/asaas/sandbox/webhook": {"POST"},
    "/api/founder/asaas/webhook-status": {"GET"},
    "/api/founder/asaas/reconcile": {"POST"},
    "/api/founder/asaas/retry-notice": {"POST"},
    "/api/founder/asaas/test-charge": {"POST"},
    "/api/founder/asaas/test-charge-config": {"GET"},
    "/api/founder/asaas/test-pix-qr": {"POST"},
    "/api/founder/asaas/test-pix-status": {"POST"},
    "/api/founder/asaas/test-customer": {"GET"},
    "/api/founder/asaas/remove-backoff": {"POST"},
    "/api/notifications/preferences": {"GET", "PUT"},
    "/api/notifications/inbox": {"GET"},
    "/api/notifications/device": {"PUT", "DELETE"},
    "/api/notifications/web-config": {"GET"},
    "/api/founder/notifications/test": {"POST"},
    "/api/notifications/read": {"POST"},
    "/api/founder/foguetinho/chat": {"POST"},
    "/api/messages": {"GET"},
    "/api/messages/<peer>": {"GET", "POST"},
    # Existing authenticated, direct-superior ticket handlers.
    "/api/support": {"GET", "POST"},
    "/api/support/<ticket_id>": {"PATCH"},
    "/api/support/history": {"GET", "POST", "DELETE"},
    "/api/founder/drive/check": {"POST"},
    "/api/founder/drive/create-folder": {"POST"},
    "/api/founder/drive/pilot-test": {"POST"},
    "/api/founder/drive/catalog-backup": {"POST"},
    "/api/founder/drive/start": {"POST"},
    "/api/founder/drive/complete": {"POST"},
    "/oauth/google/callback": {"GET"},
    "/founder/drive/provision": {"GET"},
}

def create_panel_homologation_app(client):
    import panel_registry as registry
    live = registry.customer_service()
    if not live and os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes":
        raise RuntimeError("Panel preview disabled")
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Real homologation requires real isolated database")
    verify_private_database(client,panel_only=True)
    app = create_app(client)
    app.config["LIST_SETTINGS_AVAILABLE"] = all(
        "GET" in PANEL_RULES.get(path, set())
        for path in ("/api/iptv/offer", "/api/iptv/supplier-draft"))
    app.config["REQUIRE_RENEWAL_EXPIRY"] = True
    from app_downloads import register as register_downloads
    register_downloads(app)
    from mp_wallet import register as register_mp_wallet
    register_mp_wallet(app,client)
    from mp_panel_sales import register as register_panel_checkout
    register_panel_checkout(app,client)
    from panel_access_code import register as register_panel_codes
    register_panel_codes(app, client)
    from streaming_center import register as register_streaming
    register_streaming(app, client)
    from stream_mobile import register as register_mobile_streaming
    register_mobile_streaming(app, client)
    from sigma_panel import register as register_sigma
    register_sigma(app, client)
    from founder_rescue import register as register_rescue
    register_rescue(app, client)
    from reseller_codes import register as register_codes
    register_codes(app, client)
    from founder_email_recovery import register as register_email_recovery
    register_email_recovery(app, client)
    from panel_enrollment import register as register_enrollment
    register_enrollment(app,client)
    from seller_destinations import register as register_destinations
    register_destinations(app, client)
    from founder_pix_once import register as register_founder_pix
    register_founder_pix(app, client)
    from drive_public_info import register_drive_public_info
    register_drive_public_info(app)
    if os.environ.get("IVEPLAY_DRIVE_OAUTH_ENABLED") == "yes":
        from drive_oauth_routes import register_drive_routes
        register_drive_routes(app, client)

    # Explicit operator-controlled, short-lived, high-entropy setup authorization.
    # Never enable by default or disclose whether a founder already exists.
    @app.post("/api/founder/setup")
    def founder_setup():
        import hashlib
        import hmac
        import re
        import time
        import firestore_auth as auth
        expected = os.environ.get("IVEPLAY_FOUNDER_SETUP_HASH", "")
        expires = os.environ.get("IVEPLAY_FOUNDER_SETUP_EXPIRES", "")
        if not re.fullmatch(r"[0-9a-f]{64}", expected):
            return jsonify(error="Not found"), 404
        try:
            deadline = int(expires)
        except ValueError:
            return jsonify(error="Not found"), 404
        now = int(time.time())
        if not now < deadline <= now + 3600:
            return jsonify(error="Not found"), 404
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"code", "username", "email", "password", "confirm_password"}:
            return jsonify(error="Invalid operation"), 400
        code = data["code"]
        if not isinstance(code, str) or not re.fullmatch(r"[0-9a-f]{64}", code):
            return jsonify(error="Access denied"), 403
        if not hmac.compare_digest(hashlib.sha256(code.encode("ascii")).hexdigest(), expected):
            return jsonify(error="Access denied"), 403
        if data["password"] != data["confirm_password"]:
            return jsonify(error="Invalid operation"), 400
        if not isinstance(data["email"], str) or not data["email"]:
            return jsonify(error="Invalid operation"), 400
        auth.bootstrap(client, data["username"], data["password"], require_new=True, email=data["email"])
        return jsonify(ok=True), 201

    # Device enrollment is separately feature-gated; no sending is enabled here.
    if os.environ.get("IVEPLAY_NOTIFICATION_DEVICE_REGISTRY") == "yes":
        from notification_devices import register_device_routes
        register_device_routes(app, client)
        from founder_android import register as register_android
        register_android(app, client)

    @app.post("/api/panels/<ident>/expiry-notice")
    def manual_expiry_notice(ident):
        import hashlib
        import re
        import time
        from datetime import datetime
        from zoneinfo import ZoneInfo
        from google.cloud import firestore
        import firestore_auth as auth
        from firestore_permissions import can_create_panel
        from notification_fcm import send_notice
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        if not re.fullmatch(r"[0-9a-f]{32}", ident):
            raise ValueError("Invalid panel")
        if request.content_length is None or request.content_length > 1024 or request.get_json(silent=True) != {"confirm": "EXPIRY_NOTICE"}:
            return jsonify(error="Explicit confirmation required"), 400
        now = int(time.time())
        zone = ZoneInfo("America/Sao_Paulo")
        day = datetime.fromtimestamp(now, zone).date().isoformat()
        @firestore.transactional
        def reserve(tx):
            actor_id, actor = auth.session_actor(client, tx, header[7:], now)
            target = auth.account_chain(client, tx, ident, now)[ident]
            if target.get("parent_id") != actor_id or not can_create_panel(actor["role"], target.get("role")):
                raise auth.AuthError("Forbidden")
            expiry = target.get("expires_at")
            if target.get("mode") != "monthly" or type(expiry) is not int or expiry <= now:
                raise ValueError("No active monthly subscription")
            key = hashlib.sha256(f"manual-expiry:{ident}:{expiry}:{day}".encode()).hexdigest()
            notice = client.collection("notification_inboxes").document(ident).collection("items").document(key)
            if notice.get(transaction=tx).exists:
                return False
            date = datetime.fromtimestamp(expiry, zone).strftime("%d/%m/%Y")
            tx.create(notice, {"title":"Aviso de vencimento","body":f"Sua assinatura vence em {date}.","category":"renewals","created_at":now,"read":False,"push_pending":False})
            tx.create(auth.ref(client,"audit_events",key), {"actor_id":actor_id,"action":"panel.expiry_notice.manual","target_id":ident,"created_at":now})
            return True
        if not reserve(client.transaction()):
            return jsonify(ok=True, duplicate=True, sent=0)
        try:
            delivery = send_notice(client, ident, "renewals", notice_kind="expiry_manual")
            return jsonify(ok=True, duplicate=False, sent=delivery.get("sent",0))
        except Exception as exc:
            app.logger.warning("manual_expiry_push_failed type=%s",type(exc).__name__)
            return jsonify(ok=True, duplicate=False, sent=0)

    @app.get("/avisos-celular")
    def authorize_phone():
        from flask import redirect
        response = redirect("/admin?panel=super_admin&authorize=phone", code=302)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/notifications/status")
    @app.get("/api/founder/notifications/status")
    def founder_phone_status():
        import hashlib
        import time
        from google.cloud import firestore
        from drive_founder_access import require_drive_founder
        from notification_fcm import phone_status
        import firestore_auth as auth
        header = request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)!=50:
            raise auth.AuthError("Invalid session")
        @firestore.transactional
        def check(tx):
            if request.path=="/api/notifications/status":
                from panel_push_scope import seller
                return seller(client,tx,header[7:],int(time.time()))
            return require_drive_founder(client, tx, header[7:], int(time.time()))
        uid = check(client.transaction(read_only=True))
        try:
            result = phone_status(client,uid,hashlib.sha256(header[7:].encode()).hexdigest())
        except Exception:
            return jsonify(error="unavailable"),503
        result = jsonify(result)
        result.headers["Cache-Control"]="private, no-store"
        return result

    @app.post("/api/notifications/verify")
    @app.post("/api/founder/notifications/verify")
    @app.post("/api/founder/notifications/test")
    def notification_remote_test():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from notification_fcm import send_notice
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        confirmation = "VERIFY_PHONE" if request.path.endswith("/verify") else "FCM_TEST"
        if request.content_length is None or request.content_length > 1024 or request.get_json(silent=True) != {"confirm": confirmation}:
            return jsonify(error="Explicit confirmation required"), 400
        now = int(time.time())
        @firestore.transactional
        def reserve(tx):
            from panel_push_scope import seller
            reseller=request.path=="/api/notifications/verify"
            ident=(seller if reseller else require_drive_founder)(client,tx,header[7:],now)
            key="phone_test_"+auth.digest(ident) if reseller else "founder_fcm_test_limit"
            doc = client.collection("private_integrations").document(key)
            row = doc.get(transaction=tx).to_dict() or {}
            if now - row.get("last", 0) < 60:
                return None
            tx.set(doc, {"last": now})
            return ident
        ident = reserve(client.transaction())
        if ident is None:
            return jsonify(error="Rate limit reached"), 429
        try:
            result = send_notice(client, ident, "sales", notice_kind="test")
        except (RuntimeError, ValueError, OSError):
            return jsonify(error="FCM unavailable"), 502
        response = jsonify(ok=True, **result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/notifications/web-config")
    def notification_web_config():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        @firestore.transactional
        def verify(tx):
            auth.session_actor(client, tx, header[7:], int(time.time()))
        verify(client.transaction())
        from notification_fcm import web_settings
        response = jsonify(**web_settings())
        response.headers["Cache-Control"] = "no-store"
        return response

    import founder_sale_inbox as sales

    @app.get("/api/notifications/inbox")
    def notification_inbox():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        @firestore.transactional
        def read(tx):
            ident,actor=auth.session_actor(client,tx,header[7:],int(time.time()))
            col=client.collection("notification_inboxes").document(ident).collection("items")
            rows=[]
            for doc in col.order_by("created_at",direction=firestore.Query.DESCENDING).limit(50).stream(transaction=tx):
                row=doc.to_dict()
                item={"id":doc.id,"title":row.get("title",""),"body":row.get("body",""),"created_at":row.get("created_at",0),"read":row.get("read") is True,"category":row.get("category","")}
                if item["category"]=="messages" and isinstance(row.get("peer_id"),str):
                    item["peer_id"]=row["peer_id"]
                rows.append(item)
            return ident, sales.panel_binding(client,tx,ident,actor), rows
        ident,seller,rows=read(client.transaction())
        rows=sales.combined(client,ident,seller,rows)
        response=jsonify(items=rows,unread_recent=sum(not row["read"] for row in rows),limit=50)
        response.headers["Cache-Control"]="no-store"
        return response

    @app.post("/api/notifications/read")
    def notification_read():
        import time
        import re
        from google.cloud import firestore
        import firestore_auth as auth
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict) or set(payload)!={"ids"} or not isinstance(payload["ids"],list) or not 1<=len(payload["ids"])<=50 or any(not isinstance(v,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",v) for v in payload["ids"]):
            return jsonify(error="Invalid notification IDs"),400
        regular,commercial=sales.split_ids(payload["ids"])
        if commercial:
            @firestore.transactional
            def authorize(tx):
                ident,actor=auth.session_actor(client,tx,header[7:],int(time.time()))
                return ident,sales.panel_binding(client,tx,ident,actor)
            owner,seller=authorize(client.transaction())
            if not seller:
                return jsonify(error="Invalid notification IDs"),400
            try:
                allowed={item["id"] for item in sales.recent(seller)}
            except Exception:
                return jsonify(error="Sale inbox unavailable"),503
            if not commercial.issubset(allowed):
                return jsonify(error="Invalid notification IDs"),400

        @firestore.transactional
        def apply(tx):
            ident,actor=auth.session_actor(client,tx,header[7:],int(time.time()))
            if commercial and (ident!=owner or sales.panel_binding(client,tx,ident,actor)!=seller):
                raise auth.AuthError("Invalid session")
            col=client.collection("notification_inboxes").document(ident).collection("items")
            docs=[col.document(v) for v in regular]
            existing=[doc for doc in docs if doc.get(transaction=tx).exists]
            for doc in existing:
                tx.update(doc,{"read":True})
            for key in commercial:
                tx.set(sales.markers(client,ident).document(key),{"read":True})
            return len(existing)+len(commercial)
        return jsonify(ok=True,updated=apply(client.transaction()))

    @app.route("/api/notifications/preferences",methods=["GET","PUT"])
    def notification_preferences():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        categories=("pix","sales","customers","renewals","withdrawals","activations","messages","credits")
        payload=request.get_json(silent=True) if request.method=="PUT" else None
        if request.method=="PUT":
            if not isinstance(payload,dict) or set(payload)!={"enabled","categories"} or type(payload["enabled"]) is not bool or not isinstance(payload["categories"],dict) or not (set(categories)-{"messages","credits"} <= set(payload["categories"]) <= set(categories)) or any(type(v) is not bool for v in payload["categories"].values()):
                return jsonify(error="Invalid preferences"),400
        @firestore.transactional
        def apply(tx):
            ident,_=auth.session_actor(client,tx,header[7:],int(time.time()))
            doc=client.collection("notification_preferences").document(ident)
            if request.method=="PUT":
                previous=doc.get(transaction=tx).to_dict() or {}
                updated={"enabled":payload["enabled"],"categories":{**payload["categories"],**{k:(previous.get("categories") or {}).get(k,False) is True for k in ("messages","credits") if k not in payload["categories"]}}}
                # Disabling notifications cancels any extended personal-device grants.
                epoch = previous.get("push_epoch", 0) + int(not payload["enabled"])
                tx.set(doc,{**updated,"updated_at":int(time.time()),"push_epoch":epoch})
                return updated
            row=doc.get(transaction=tx).to_dict() or {}
            saved=row.get("categories") or {}
            return {"enabled":row.get("enabled") is True,"categories":{k:saved.get(k,k not in ("messages","credits")) is True for k in categories}}
        from notification_fcm import web_settings
        result = apply(client.transaction())
        ready = result["enabled"] and os.getenv("IVEPLAY_NOTIFICATION_FCM_SEND") == "yes" and web_settings()["ready"]
        response=jsonify(**result,push_ready=ready)
        response.headers["Cache-Control"]="no-store"
        return response

    @app.post("/api/founder/asaas/remove-backoff")
    def asaas_remove_backoff():
        import time
        import json
        import re
        import urllib.request
        import urllib.error
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        if request.get_json(silent=True)!={"confirm":"REMOVE_SANDBOX_BACKOFF"}:
            return jsonify(error="Explicit confirmation required"),400
        key=os.environ.get("ASAAS_API_KEY","").strip()
        if os.environ.get("ASAAS_ENVIRONMENT")!="sandbox" or not key.startswith("$aact_hmlg_"):
            return jsonify(error="Sandbox configuration required"),503
        now=int(time.time())
        @firestore.transactional
        def reserve(tx):
            require_drive_founder(client,tx,header[7:],now)
            doc=client.collection("private_integrations").document("asaas_backoff_manual_limit")
            old=doc.get(transaction=tx).to_dict() or {}
            if now-old.get("last",0)<300:
                return False
            tx.set(doc,{"last":now})
            return True
        if not reserve(client.transaction()):
            return jsonify(error="Manual operation limit reached"),429
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):
                return None
        opener=urllib.request.build_opener(NoRedirect())
        base="https://api-sandbox.asaas.com/v3/webhooks"
        headers={"access_token":key,"User-Agent":"IVEPLAY/1.0","Accept":"application/json"}
        try:
            matches=[]
            for offset in range(0,500,100):
                req=urllib.request.Request(base+"?limit=100&offset="+str(offset),headers=headers,method="GET")
                with opener.open(req,timeout=8) as response:
                    data=json.loads(response.read(262144))
                if not isinstance(data,dict) or not isinstance(data.get("data"),list):
                    return jsonify(error="Unexpected provider response"),502
                matches.extend(row for row in data["data"] if isinstance(row,dict) and row.get("name")=="IVEPLAY FINANCEIRO SANDBOX" and row.get("url")=="https://iveplay-painel-homologacao.onrender.com/api/asaas/sandbox/webhook")
                if data.get("hasMore") is not True:
                    break
            else:
                return jsonify(error="Webhook list exceeds safe limit"),409
            if len(matches)!=1 or matches[0].get("enabled") is not True:
                return jsonify(error="Expected unique enabled webhook not found"),409
            ident=matches[0].get("id")
            if not isinstance(ident,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",ident):
                return jsonify(error="Invalid webhook identifier"),502
            from drive_founder_access import authorize_drive_session
            authorize_drive_session(client,header[7:])
            req=urllib.request.Request(base+"/"+ident+"/removeBackoff",headers=headers,method="POST")
            with opener.open(req,timeout=8) as response:
                if response.status!=204:
                    return jsonify(error="Unexpected provider status"),502
        except urllib.error.HTTPError as exc:
            return jsonify(error="Asaas HTTP "+str(exc.code)),502
        except (OSError,ValueError,TypeError):
            return jsonify(error="Asaas unavailable"),502
        return jsonify(ok=True,provider_status=204,environment="sandbox")

    @app.get("/api/founder/asaas/webhook-status")
    def asaas_webhook_status():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        expected=os.environ.get("ASAAS_WEBHOOK_TOKEN","")
        configured=os.environ.get("ASAAS_ENVIRONMENT")=="sandbox" and 32<=len(expected)<=255 and not any(ch.isspace() for ch in expected) and not expected.startswith("$aact_")
        @firestore.transactional
        def read(tx):
            require_drive_founder(client,tx,header[7:],int(time.time()))
            rows=[]
            for doc in client.collection("asaas_sandbox_inbox").order_by("received_at",direction=firestore.Query.DESCENDING).limit(20).stream(transaction=tx):
                row=doc.to_dict()
                if row.get("environment")=="sandbox":
                    rows.append({"event":row.get("event"),"received_at":row.get("received_at"),"status":row.get("status")})
            return rows
        response=jsonify(ok=True,environment="sandbox",token_configured=configured,events=read(client.transaction()),limit=20)
        response.headers["Cache-Control"]="no-store"
        return response

    @app.get("/api/founder/asaas/test-customer")
    def asaas_test_customer():
        import json
        import re
        import time
        import urllib.request
        import urllib.parse
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from asaas_payment_reconciliation import NoRedirect
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        @firestore.transactional
        def authorize(tx):
            require_drive_founder(client, tx, header[7:], int(time.time()))
        authorize(client.transaction())
        key = os.environ.get("ASAAS_API_KEY", "").strip()
        if os.environ.get("ASAAS_ENVIRONMENT") != "sandbox" or not key.startswith("$aact_hmlg_"):
            return jsonify(error="Sandbox unavailable"), 503
        query = urllib.parse.urlencode({"name": "Iveplayteste", "limit": 100})
        req = urllib.request.Request("https://api-sandbox.asaas.com/v3/customers?" + query,
            headers={"access_token": key, "User-Agent": "IVEPLAY/1.0", "Accept": "application/json"})
        try:
            with urllib.request.build_opener(NoRedirect()).open(req, timeout=10) as response:
                raw = response.read(524289)
                if response.status != 200 or len(raw) > 524288:
                    raise ValueError("Invalid response")
            data = json.loads(raw)
            rows = data["data"]
            if not isinstance(rows, list) or data.get("hasMore") is not False:
                raise ValueError("Incomplete results")
            matches = [row["id"] for row in rows if isinstance(row, dict)
                       and str(row.get("name", "")).casefold() == "iveplayteste"
                       and row.get("deleted") is not True
                       and isinstance(row.get("id"), str)
                       and re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", row["id"])]
        except (OSError, ValueError, TypeError, KeyError):
            return jsonify(error="Customer lookup unavailable"), 502
        authorize(client.transaction())
        response = jsonify(ok=True, environment="sandbox", matches=len(matches),
                           customer_id=matches[0] if len(matches) == 1 else None)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/founder/asaas/test-charge-config")
    def asaas_test_charge_config():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        @firestore.transactional
        def authorize(tx):
            require_drive_founder(client, tx, header[7:], int(time.time()))
        authorize(client.transaction())
        from asaas_sandbox_checkout_config import sandbox_checkout_config
        return jsonify(**sandbox_checkout_config())

    @app.post("/api/founder/asaas/test-charge")
    def asaas_test_charge():
        import time
        import re
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from asaas_sandbox_charge_create import create_test_charge
        from asaas_payment_reconciliation import ReconciliationError
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        if request.content_length is None or request.content_length > 1024:
            return jsonify(error="Invalid request"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"confirm", "request_id"} or data["confirm"] != ("CREATE_SANDBOX_PIX" if os.environ.get("IVEPLAY_ASAAS_TEST_BILLING_TYPE") == "PIX" else "CREATE_SANDBOX_BOLETO") or not isinstance(data["request_id"], str) or not re.fullmatch(r"[a-f0-9]{32}", data["request_id"]):
            return jsonify(error="Explicit sandbox confirmation required"), 400
        from asaas_sandbox_checkout_config import sandbox_checkout_config
        if not sandbox_checkout_config()["enabled"]:
            return jsonify(error="Sandbox charge creation disabled"), 503
        @firestore.transactional
        def reserve(tx):
            now = int(time.time())
            ident = require_drive_founder(client, tx, header[7:], now)
            doc = client.collection("private_integrations").document("asaas_test_charge_limit")
            row = doc.get(transaction=tx).to_dict() or {}
            if now - row.get("last", 0) < 300:
                return None
            tx.set(doc, {"last": now})
            return ident
        ident = reserve(client.transaction())
        if ident is None:
            return jsonify(error="Rate limit reached"), 429
        try:
            result = create_test_charge(client, seller_id=ident, request_id=data["request_id"])
        except (ReconciliationError, ValueError):
            return jsonify(error="Test charge not confirmed; verify before retrying"), 409
        response = jsonify(ok=True, **result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/founder/asaas/test-pix-status")
    def asaas_test_pix_status():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from asaas_sandbox_payment_evidence import read_payment_status
        from asaas_payment_reconciliation import ReconciliationError
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        data=request.get_json(silent=True)
        if request.content_length is None or request.content_length>1024 or not isinstance(data,dict) or set(data)!={"payment_id"}:
            return jsonify(error="Invalid request"),400
        @firestore.transactional
        def authorize(tx):
            return require_drive_founder(client,tx,header[7:],int(time.time()))
        ident=authorize(client.transaction())
        try:
            result=read_payment_status(client,seller_id=ident,payment_id=data["payment_id"])
        except (ReconciliationError,ValueError):
            return jsonify(error="Sandbox payment status unavailable"),409
        if authorize(client.transaction())!=ident:
            raise auth.AuthError("Session changed")
        return jsonify(**result)

    @app.post("/api/founder/asaas/test-pix-qr")
    def asaas_test_pix_qr():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from asaas_sandbox_pix_qr import get_bound_pix_qr
        from asaas_payment_reconciliation import ReconciliationError
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        if request.content_length is None or request.content_length > 1024:
            return jsonify(error="Invalid request"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"payment_id"}:
            return jsonify(error="Invalid request"), 400
        @firestore.transactional
        def authorize(tx):
            if request.path=="/api/notifications/status":
                from panel_push_scope import seller
                return seller(client,tx,header[7:],int(time.time()))
            return require_drive_founder(client, tx, header[7:], int(time.time()))
        ident = authorize(client.transaction())
        try:
            result = get_bound_pix_qr(client, seller_id=ident, payment_id=data["payment_id"])
        except (ReconciliationError, ValueError):
            return jsonify(error="Sandbox PIX QR unavailable"), 409
        if authorize(client.transaction()) != ident:
            raise auth.AuthError("Session changed")
        return jsonify(**result)

    @app.post("/api/founder/asaas/retry-notice")
    def asaas_retry_notice():
        import hashlib
        import re
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from notification_fcm import send_notice
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        if request.content_length is None or request.content_length > 1024:
            return jsonify(error="Invalid request"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"confirm", "payment_id"} or data["confirm"] != "RETRY_SANDBOX_NOTICE" or not isinstance(data["payment_id"], str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", data["payment_id"]):
            return jsonify(error="Explicit confirmation required"), 400
        if os.environ.get("ASAAS_ENVIRONMENT") != "sandbox" or os.environ.get("IVEPLAY_ASAAS_SANDBOX_PUSH") != "yes":
            return jsonify(error="Sandbox push disabled"), 503
        payment_id = data["payment_id"]
        notice_id = hashlib.sha256(("asaas-sandbox:" + payment_id).encode()).hexdigest()
        @firestore.transactional
        def reserve(tx):
            now = int(time.time())
            ident = require_drive_founder(client, tx, header[7:], now)
            binding = client.collection("private_asaas_sandbox_bindings").document(payment_id).get(transaction=tx).to_dict() or {}
            notice = client.collection("notification_inboxes").document(ident).collection("items").document(notice_id).get(transaction=tx).to_dict() or {}
            if binding.get("seller_id") != ident or binding.get("environment") != "sandbox" or binding.get("purpose") != "panel_sale_test" or notice.get("environment") != "sandbox" or notice.get("category") != "sales":
                raise auth.AuthError("Verified notice unavailable")
            lock = client.collection("private_integrations").document("asaas_notice_retry_limit")
            previous = lock.get(transaction=tx).to_dict() or {}
            if now - previous.get("last", 0) < 300:
                return None
            tx.set(lock, {"last": now})
            return ident
        ident = reserve(client.transaction())
        if ident is None:
            return jsonify(error="Rate limit reached"), 429
        try:
            result = send_notice(client, ident, "sales", notice_kind="sandbox_payment")
        except Exception:
            return jsonify(error="FCM retry not confirmed"), 502
        response = jsonify(ok=True, environment="sandbox", **result)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/founder/asaas/reconcile")
    def asaas_reconcile():
        import re
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder, authorize_drive_session
        from asaas_sandbox_event_processor import reconcile_event
        from asaas_payment_reconciliation import ReconciliationError
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        if request.content_length is None or request.content_length > 2048:
            return jsonify(error="Invalid reconciliation request"), 400
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"confirm"} or payload["confirm"] != "RECONCILE_SANDBOX":
            return jsonify(error="Explicit confirmation required"), 400
        now = int(time.time())
        @firestore.transactional
        def reserve(tx):
            require_drive_founder(client, tx, header[7:], now)
            doc = client.collection("private_integrations").document("asaas_reconcile_limit")
            old = doc.get(transaction=tx).to_dict() or {}
            if now - old.get("last", 0) < 60:
                return False
            tx.set(doc, {"last": now})
            return True
        if not reserve(client.transaction()):
            return jsonify(error="Rate limit reached"), 429
        if os.environ.get("ASAAS_ENVIRONMENT") != "sandbox" or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") != "yes":
            return jsonify(ok=False, reason="sandbox_reconciliation_disabled"), 503
        # At most three provider requests per invocation. No wallet or account mutation.
        candidates = client.collection("asaas_sandbox_inbox").where(
            filter=firestore.FieldFilter("status", "==", "pending_verification")).limit(30).stream()
        keys = [doc.id for doc in candidates if (doc.to_dict() or {}).get("event") == "PAYMENT_RECEIVED" and re.fullmatch(r"[0-9a-f]{64}", doc.id)][:3]
        results = []
        push_results = []
        for key in keys:
            authorize_drive_session(client, header[7:])
            try:
                outcome = reconcile_event(client, key)
                results.append(outcome["status"])
                if outcome.get("notice_created"):
                    allowed = {"device_expired_or_changed", "invalid_session_reference", "invalid_device_token", "token_mismatch", "session_expired_or_missing", "account_inactive", "session_revoked", "preferences_disabled", "permission_denied", "authentication_failed", "not_found", "invalid_argument", "provider_unavailable", "quota_exceeded", "provider_error"}
                    counts = outcome.get("push_diagnostics", {})
                    push_results.append({
                        "accepted": outcome.get("push_accepted", 0),
                        "enabled": outcome.get("push_enabled"),
                        "error": outcome.get("push_error", False),
                        "diagnostics": {k: v for k, v in counts.items() if k in allowed and type(v) is int and 0 < v <= 50}
                    })
            except (ReconciliationError, ValueError, auth.AuthError):
                results.append("verification_failed")
        authorize_drive_session(client, header[7:])
        response = jsonify(ok=True, environment="sandbox", processed=len(results), results=results, push_results=push_results)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/asaas/sandbox/webhook")
    def asaas_sandbox_webhook():
        import hmac
        import hashlib
        import re
        import time
        from google.cloud import firestore
        expected=os.environ.get("ASAAS_WEBHOOK_TOKEN","")
        if os.environ.get("ASAAS_ENVIRONMENT")!="sandbox" or not 32<=len(expected)<=255 or any(ch.isspace() for ch in expected) or expected.startswith("$aact_"):
            return jsonify(error="Webhook unavailable"),503
        supplied=request.headers.get("asaas-access-token","")
        if len(supplied)>255 or not hmac.compare_digest(supplied.encode(),expected.encode()):
            return jsonify(error="Forbidden"),403
        if request.content_length is None or not 1<=request.content_length<=131072:
            return jsonify(error="Invalid payload size"),400
        payload=request.get_json(silent=True)
        if not isinstance(payload,dict):
            return jsonify(error="Invalid event"),400
        event_id=payload.get("id")
        event=payload.get("event")
        if not isinstance(event_id,str) or not re.fullmatch(r"[A-Za-z0-9_&-]{1,200}",event_id) or not isinstance(event,str) or not re.fullmatch(r"[A-Z_]{1,100}",event):
            return jsonify(error="Invalid event"),400
        allowed={"PAYMENT_CREATED","PAYMENT_CONFIRMED","PAYMENT_RECEIVED","PAYMENT_OVERDUE","PAYMENT_DELETED","PAYMENT_REFUNDED","PAYMENT_REFUND_IN_PROGRESS","PAYMENT_CHARGEBACK_REQUESTED"}
        if event not in allowed:
            return jsonify(ok=True,ignored=True)
        payment=payload.get("payment")
        if not isinstance(payment,dict) or not isinstance(payment.get("id"),str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment["id"]):
            return jsonify(error="Invalid payment"),400
        key=hashlib.sha256(event_id.encode()).hexdigest()
        doc=client.collection("asaas_sandbox_inbox").document(key)
        @firestore.transactional
        def receive(tx):
            old=doc.get(transaction=tx).to_dict()
            if old:
                return old.get("event")==event and old.get("payment_id")==payment["id"]
            tx.create(doc,{"event_id":event_id,"event":event,"payment_id":payment["id"],"received_at":int(time.time()),"status":"pending_verification","environment":"sandbox"})
            return True
        if not receive(client.transaction()):
            return jsonify(error="Conflicting event"),409
        # Process only authenticated, bound sandbox receipts using provider verification.
        # The inbox is durable and the processor is transactional/idempotent.
        if event == "PAYMENT_RECEIVED" and os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") == "yes":
            from asaas_sandbox_event_processor import reconcile_event
            try:
                outcome = reconcile_event(client, key)
            except Exception as exc:
                app.logger.warning("sandbox_auto_reconcile_failed type=%s", type(exc).__name__)
                return jsonify(ok=False, retry=True), 503
            if outcome.get("status") in {"changed_retry", "not_verified"}:
                return jsonify(ok=False, retry=True), 503
            app.logger.info("sandbox_auto_reconcile status=%s", outcome.get("status"))
        return jsonify(ok=True)

    @app.post("/api/founder/asaas/test")
    def asaas_test():
        import time
        import json
        import urllib.request
        import urllib.error
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        if request.get_json(silent=True)!={"confirm":"ASAAS_SANDBOX_TEST"}:
            return jsonify(error="Explicit confirmation required"),400
        now=int(time.time())
        @firestore.transactional
        def reserve(tx):
            require_drive_founder(client,tx,header[7:],now)
            doc=client.collection("private_integrations").document("founder_asaas_test_limit")
            row=doc.get(transaction=tx).to_dict() or {}
            count=row.get("count",0) if row.get("day")==now//86400 else 0
            if type(count) is not int or not 0<=count<10 or now-row.get("last",0)<5:
                return False
            tx.set(doc,{"day":now//86400,"count":count+1,"last":now})
            return True
        if not reserve(client.transaction()):
            return jsonify(error="Test limit reached"),429
        key=os.environ.get("ASAAS_API_KEY","").strip()
        if os.environ.get("ASAAS_ENVIRONMENT")!="sandbox" or not key.startswith("$aact_hmlg_"):
            return jsonify(ok=False,reason="sandbox_configuration_required"),503
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs):
                return None
        req=urllib.request.Request("https://api-sandbox.asaas.com/v3/finance/balance",headers={"access_token":key,"User-Agent":"IVEPLAY/1.0","Accept":"application/json"},method="GET")
        try:
            with urllib.request.build_opener(NoRedirect()).open(req,timeout=10) as response:
                data=json.loads(response.read(16384))
                if response.status!=200 or not isinstance(data,dict) or type(data.get("balance")) not in (int,float):
                    return jsonify(ok=False,reason="unexpected_response"),502
        except urllib.error.HTTPError as exc:
            return jsonify(ok=False,reason="provider_http_"+str(exc.code)),502
        except (OSError,ValueError,TypeError):
            return jsonify(ok=False,reason="provider_unavailable"),502
        from drive_founder_access import authorize_drive_session
        authorize_drive_session(client,header[7:])
        return jsonify(ok=True,environment="sandbox",operation="read_only")

    @app.post("/api/founder/foguetinho/test")
    def foguetinho_test():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder
        from foguetinho_gemini import test_connection
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        if request.get_json(silent=True) != {"confirm": "GEMINI_TEST"}:
            return jsonify(error="Explicit confirmation required"), 400
        token = header[7:]
        now = int(time.time())
        day = now // 86400
        @firestore.transactional
        def reserve(tx):
            require_drive_founder(client, tx, token, now)
            doc = client.collection("private_integrations").document("founder_gemini_test_limit")
            row = doc.get(transaction=tx).to_dict() or {}
            count = row.get("count", 0) if row.get("day") == day else 0
            if type(count) is not int or count < 0 or count >= 3:
                return False
            tx.set(doc, {"day": day, "count": count + 1})
            return True
        if not reserve(client.transaction()):
            return jsonify(error="Daily pilot limit reached"), 429
        try:
            result = test_connection()
        except (RuntimeError, ValueError, KeyError, TypeError):
            app.logger.warning("foguetinho_gemini_test_failed")
            return jsonify(error="Gemini test unavailable"), 502
        from drive_founder_access import authorize_drive_session
        authorize_drive_session(client, token)
        return jsonify(ok=True, **result)

    @app.post("/api/founder/foguetinho/chat")
    def foguetinho_chat():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from firestore_permissions import ROLES, FOUNDER
        from drive_founder_access import require_drive_founder
        from foguetinho_gemini import chat
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        token = header[7:]
        def verified_actor(tx, now):
            ident, actor = auth.session_actor(client, tx, token, now)
            role = actor.get("role")
            if role not in ROLES:
                raise auth.AuthError("Forbidden")
            if role == FOUNDER:
                require_drive_founder(client, tx, token, now)
            return ident, role
        @firestore.transactional
        def verify(tx):
            return verified_actor(tx, int(time.time()))
        verify(client.transaction())
        if request.content_length is None or request.content_length > 40000:
            return jsonify(error="Invalid conversation size"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"messages"}:
            return jsonify(error="Invalid conversation"), 400
        messages = data["messages"]
        if not isinstance(messages, list) or not 1 <= len(messages) <= 7 or len(messages) % 2 != 1:
            return jsonify(error="Invalid conversation"), 400
        for i, item in enumerate(messages):
            expected = "user" if i % 2 == 0 else "model"
            if not isinstance(item, dict) or set(item) != {"role", "text"} or item["role"] != expected:
                return jsonify(error="Invalid turn"), 400
            value = item["text"]
            if not isinstance(value, str) or not value.strip() or len(value) > (1000 if expected == "user" else 2000):
                return jsonify(error="Invalid text"), 400
        now = int(time.time())
        @firestore.transactional
        def reserve(tx):
            ident, role = verified_actor(tx, now)
            doc = client.collection("private_integrations").document("founder_gemini_chat_limit")
            row = doc.get(transaction=tx).to_dict() or {}
            count = row.get("count", 0) if row.get("day") == now // 86400 else 0
            # Approved free-tier budget: leave 100 of the displayed 500 requests unused.
            if type(count) is not int or count < 0 or count >= 400:
                return "platform_daily"
            recent = row.get("recent", [])
            if not isinstance(recent, list) or any(type(v) is not int for v in recent):
                return "interval"
            recent = [v for v in recent if v > now - 60]
            if len(recent) >= 10:
                return "interval"
            reseller_count = row.get("reseller_count", count) if row.get("day") == now // 86400 else 0
            if type(reseller_count) is not int or reseller_count < 0:
                return "platform_daily"
            personal = client.collection("private_integrations").document("gemini_quota_" + ident)
            usage = personal.get(transaction=tx).to_dict() or {}
            used = usage.get("count", 0) if usage.get("day") == now // 86400 else 0
            last = usage.get("last", 0)
            if type(used) is not int or used < 0 or used >= (100 if role == FOUNDER else 50):
                return "personal_daily"
            if role != FOUNDER and reseller_count >= 300:
                return "platform_daily"
            if type(last) is not int or now - last < 5:
                return "interval"
            tx.set(doc, {"day": now // 86400, "count": count + 1, "last": now, "recent": recent + [now], "reseller_count": reseller_count + int(role != FOUNDER)})
            tx.set(personal, {"day": now // 86400, "count": used + 1, "last": now})
            return ident, role
        reserved = reserve(client.transaction())
        if isinstance(reserved, str):
            response = jsonify(error="Conversation limit reached", reason=reserved)
            response.headers["Retry-After"] = str(60 if reserved == "interval" else 86400 - now % 86400)
            return response, 429
        try:
            result = chat(messages, role=reserved[1])
        except (RuntimeError, ValueError, KeyError, TypeError, AttributeError):
            app.logger.warning("foguetinho_gemini_chat_failed")
            return jsonify(error="Gemini chat unavailable"), 502
        if verify(client.transaction()) != reserved:
            raise auth.AuthError("Session changed")
        return jsonify(ok=True, **result)

    @app.post("/api/panel-sale/offers/<offer_id>/buyer-demo")
    def hosted_buyer_demo(offer_id):
        from asaas_hosted_panel_preview import buyer_demo
        from asaas_payment_reconciliation import ReconciliationError
        if (os.environ.get("IVEPLAY_HOSTED_PANEL_SANDBOX_ENABLED")!="yes"
                or request.headers.get("Origin")!="https://"+request.host):
            return jsonify(error="Unavailable"),403
        if request.content_length is None or not 1<=request.content_length<=16384:
            return jsonify(error="Invalid request"),400
        data=request.get_json(silent=True)
        if not isinstance(data,dict):
            return jsonify(error="Invalid request"),400
        allowed={"request_id","action","confirm"}
        if data.get("action")=="stage":
            allowed.add("buyer")
        elif data.get("action")=="activate-demo":
            allowed.add("password")
        if set(data)!=allowed or data["confirm"]!="SANDBOX_ONLY":
            return jsonify(error="Explicit Sandbox action required"),400
        if data["action"]=="stage":
            from firestore_panel_sale_registration import validate_buyer
            from firestore_auth import AuthError
            buyer=data["buyer"]
            if not isinstance(buyer,dict) or set(buyer)!={"full_name","email","whatsapp","username","password","confirm_password"}:
                return jsonify(error="Invalid registration fields"),400
            try:
                validate_buyer(**buyer)
            except (ValueError,AuthError):
                return jsonify(error="Invalid registration fields"),400
            # The hosted sandbox stores synthetic identities only.
        try:
            if data["action"] in ("prepare-pix","refresh-pix"):
                from asaas_hosted_panel_preview import operate
                if os.environ.get("IVEPLAY_HOSTED_BUYER_PIX_ENABLED")!="yes":
                    return jsonify(error="Buyer Sandbox PIX disabled"),403
                result=operate(client,None,offer_id,
                               "prepare" if data["action"]=="prepare-pix" else "refresh",
                               buyer_request_id=data["request_id"])
            else:
                result=buyer_demo(client,offer_id,data["request_id"],data["action"],password=data.get("password"))
        except (ReconciliationError,RuntimeError):
            return jsonify(error="Sandbox registration unavailable"),409
        response=jsonify(result)
        response.headers["Cache-Control"]="no-store"
        return response

    @app.before_request
    def panel_scope():
        rule = request.url_rule
        if rule is None:
            return jsonify(error="Not found"), 404
        method = "GET" if request.method == "HEAD" else request.method
        if live and (registry.excluded(rule.rule) or rule.rule.startswith(("/api/panel-sale/", "/panel-sale/"))):
            return jsonify(error="Not found"), 404
        if rule.rule == "/static/<path:filename>" and method == "GET":
            return None
        # Single-device founder-only pairing; device proof remains mandatory.
        if (rule.rule=="/api/clients/claim" and method=="POST"
                and os.environ.get("IVEPLAY_HOSTED_MAC_PAIRING_ENABLED")=="yes"):
            return None
        # Annual activation is an explicit, separately controlled homologation operation.
        # Keep the default deny policy and all legacy recovery routes closed.
        if (rule.rule == "/api/clients/<ident>/activate" and method == "POST"
                and os.environ.get("IVEPLAY_PANEL_ANNUAL_ACTIVATION_ENABLED") == "yes"):
            return None
        # Paired new-MAC transfers require a separate operator opt-in.
        # Never allow original-MAC recovery or emulator-only request routes here.
        if (rule.rule == "/api/clients/<ident>/transfer-license" and method == "POST"
                and os.environ.get("IVEPLAY_PANEL_MAC_TRANSFER_ENABLED") == "yes"):
            return None
        if (live and rule.rule=="/api/panel-pix" and method=="POST"
                and "panel_pix_notice" in app.extensions):
            return None
        # Hosted offer preview only. Never expose registration or checkout mutations.
        if os.environ.get("IVEPLAY_HOSTED_PANEL_OFFER_PREVIEW")=="yes":
            preview_rules={
                "/api/panel-sale/offers":{"GET","POST"},
                "/api/panel-sale/offers/<offer_id>/deactivate":{"POST"},
                "/api/panel-sale/offers/<offer_id>":{"GET"},
                "/api/panel-sale/offers/<offer_id>/buyer-demo":{"POST"},
                "/panel-sale/<offer_id>":{"GET"},
            }
            if method in preview_rules.get(rule.rule,set()):
                return None
        if (os.environ.get("IVEPLAY_HOSTED_PANEL_OFFER_PREVIEW")=="yes"
                and os.environ.get("IVEPLAY_HOSTED_PANEL_SANDBOX_ENABLED")=="yes"
                and rule.rule=="/api/panel-sale/offers/<offer_id>/hosted-sandbox" and method=="POST"):
            return None
        if method not in PANEL_RULES.get(rule.rule, set()):
            return jsonify(error="Not found" if live else "Unavailable in panel homologation"), 404

    # The Mercado Pago view reads local receipts. Never warm the legacy account on startup.

    # Health must not misrepresent the real Firestore preview as an emulator.
    if live:
        phase = registry.check(client)
        def public_health():
            # The local rescue guide can read only this public, uncredentialed probe.
            response = jsonify(ok=True, mode="panel-"+phase,
                catalog=app.extensions.get("iveplay_catalog_client") is client,
                checkout="iveplay_commercial_checkout" in app.extensions)
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Expose-Headers"] = "Retry-After"
            response.headers["Cache-Control"] = "no-store"
            return response
        app.view_functions["health"] = public_health
    else:
        app.view_functions["health"] = lambda: jsonify(ok=True, mode="panel-homologation")
    return app
