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
