"""Restricted administrative homologation factory; never a production payment API."""
import os
from flask import jsonify, request
from firestore_private_preflight import verify_private_database
from firestore_api_pilot import create_app

# Exact rule and method pairs. No device enrollment, payment, withdrawal,
# supplier credentials, public sales or unrestricted activation routes.
PANEL_RULES = {
    "/health": {"GET"},
    "/iveplay-info": {"GET"},
    "/privacy": {"GET"},
    "/terms": {"GET"},
    "/admin": {"GET"},
    "/api/login": {"POST"},
    "/api/founder/setup": {"POST"},
    "/api/logout": {"POST"},
    "/api/session/resume": {"POST"},
    "/api/me": {"GET"},
    "/api/panels": {"GET", "POST"},
    "/api/panels/<ident>": {"PATCH"},
    "/api/clients": {"GET"},
    "/api/clients/<client_id>/contact": {"GET", "PUT"},
    "/api/apps": {"GET"},
    "/api/admin/apps": {"GET"},
    "/api/credits": {"GET"},
    "/api/credits/history": {"GET"},
    "/api/finance": {"GET"},
    "/api/session/history": {"GET"},
    "/api/session/change-password": {"POST"},
    "/api/session/revoke-all": {"POST"},
    "/api/config": {"GET"},
    "/api/operations": {"GET"},
    "/api/founder/foguetinho/test": {"POST"},
    "/api/founder/foguetinho/chat": {"POST"},
    "/api/founder/foguetinho/chat": {"POST"},
    "/api/founder/foguetinho/chat": {"POST"},
    "/api/messages": {"GET"},
    "/api/messages/<peer>": {"GET", "POST"},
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
    if os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes":
        raise RuntimeError("Panel preview disabled")
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Real homologation requires real isolated database")
    verify_private_database(client)
    app = create_app(client)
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
        from drive_founder_access import require_drive_founder, authorize_drive_session
        from foguetinho_gemini import chat
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        token = header[7:]
        authorize_drive_session(client, token)
        if request.content_length is None or request.content_length > 40000:
            return jsonify(error="Invalid conversation"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"messages", "confirm"} or data["confirm"] != "GEMINI_CHAT":
            return jsonify(error="Explicit confirmation required"), 400
        messages = data["messages"]
        if not isinstance(messages, list) or not 1 <= len(messages) <= 7 or len(messages) % 2 != 1:
            return jsonify(error="Invalid conversation"), 400
        for i, item in enumerate(messages):
            expected = "user" if i % 2 == 0 else "model"
            if not isinstance(item, dict) or set(item) != {"role", "text"} or item["role"] != expected:
                return jsonify(error="Invalid conversation"), 400
            value = item["text"]
            if not isinstance(value, str) or not value.strip() or len(value) > (1000 if expected == "user" else 2000):
                return jsonify(error="Invalid conversation"), 400
        now = int(time.time())
        day = now // 86400
        @firestore.transactional
        def reserve(tx):
            require_drive_founder(client, tx, token, now)
            doc = client.collection("private_integrations").document("founder_gemini_chat_limit")
            row = doc.get(transaction=tx).to_dict() or {}
            count = row.get("count", 0) if row.get("day") == day else 0
            last = row.get("last", 0) if row.get("day") == day else 0
            if type(count) is not int or type(last) is not int or count < 0 or count >= 20 or now - last < 5:
                return False
            tx.set(doc, {"day": day, "count": count + 1, "last": now})
            return True
        if not reserve(client.transaction()):
            return jsonify(error="Limite de teste atingido ou aguarde alguns segundos."), 429
        try:
            result = chat(messages)
        except (RuntimeError, ValueError, KeyError, TypeError):
            app.logger.warning("foguetinho_gemini_chat_failed")
            return jsonify(error="Gemini indisponível"), 502
        authorize_drive_session(client, token)
        return jsonify(ok=True, **result)

    @app.post("/api/founder/foguetinho/chat")
    def foguetinho_chat():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder, authorize_drive_session
        from foguetinho_gemini import chat
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        token = header[7:]
        authorize_drive_session(client, token)
        if request.content_length is None or request.content_length > 24000:
            return jsonify(error="Invalid conversation"), 400
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"messages"}:
            return jsonify(error="Invalid conversation"), 400
        messages = data["messages"]
        if not isinstance(messages, list) or len(messages) not in (1, 3, 5, 7):
            return jsonify(error="Invalid conversation"), 400
        for i, item in enumerate(messages):
            expected = "user" if i % 2 == 0 else "model"
            if not isinstance(item, dict) or set(item) != {"role", "text"} or item["role"] != expected:
                return jsonify(error="Invalid conversation"), 400
            value = item["text"]
            if not isinstance(value, str) or not value.strip() or len(value) > (1000 if expected == "user" else 2000):
                return jsonify(error="Invalid conversation"), 400
        now = int(time.time())
        day = now // 86400

        @firestore.transactional
        def reserve(tx):
            require_drive_founder(client, tx, token, now)
            doc = client.collection("private_integrations").document("founder_gemini_chat_limit")
            row = doc.get(transaction=tx).to_dict() or {}
            count = row.get("count", 0) if row.get("day") == day else 0
            last = row.get("last", 0)
            if type(count) is not int or count < 0 or count >= 10 or type(last) is not int or now - last < 5:
                return False
            tx.set(doc, {"day": day, "count": count + 1, "last": now})
            return True

        if not reserve(client.transaction()):
            return jsonify(error="Chat pilot limit reached"), 429
        try:
            result = chat(messages)
        except (RuntimeError, ValueError, KeyError, TypeError):
            app.logger.warning("foguetinho_gemini_chat_failed")
            return jsonify(error="Gemini chat unavailable"), 502
        authorize_drive_session(client, token)
        return jsonify(ok=True, **result)

    @app.post("/api/founder/foguetinho/chat")
    def foguetinho_chat():
        import time
        from google.cloud import firestore
        import firestore_auth as auth
        from drive_founder_access import require_drive_founder, authorize_drive_session
        from foguetinho_gemini import chat
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) > 300:
            raise auth.AuthError("Invalid session")
        token = header[7:]
        authorize_drive_session(client, token)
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
            require_drive_founder(client, tx, token, now)
            doc = client.collection("private_integrations").document("founder_gemini_chat_limit")
            row = doc.get(transaction=tx).to_dict() or {}
            count = row.get("count", 0) if row.get("day") == now // 86400 else 0
            last = row.get("last", 0)
            if type(count) is not int or count < 0 or count >= 20:
                return False
            if type(last) is not int or now - last < 5:
                return False
            tx.set(doc, {"day": now // 86400, "count": count + 1, "last": now})
            return True
        if not reserve(client.transaction()):
            return jsonify(error="Conversation limit reached"), 429
        try:
            result = chat(messages)
        except (RuntimeError, ValueError, KeyError, TypeError, AttributeError):
            app.logger.warning("foguetinho_gemini_chat_failed")
            return jsonify(error="Gemini chat unavailable"), 502
        authorize_drive_session(client, token)
        return jsonify(ok=True, **result)

    @app.before_request
    def panel_scope():
        rule = request.url_rule
        if rule is None:
            return jsonify(error="Not found"), 404
        method = "GET" if request.method == "HEAD" else request.method
        if rule.rule == "/static/<path:filename>" and method == "GET":
            return None
        if method not in PANEL_RULES.get(rule.rule, set()):
            return jsonify(error="Unavailable in panel homologation"), 404

    # Health must not misrepresent the real Firestore preview as an emulator.
    app.view_functions["health"] = lambda: jsonify(ok=True, mode="panel-homologation")
    return app
