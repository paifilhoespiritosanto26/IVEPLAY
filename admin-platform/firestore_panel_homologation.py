"""Restricted administrative homologation factory; never a production payment API."""
import os
from flask import jsonify, request
from firestore_private_preflight import verify_private_database
from firestore_api_pilot import create_app

# Exact rule and method pairs. No device enrollment, payment, withdrawal,
# supplier credentials, public sales or unrestricted activation routes.
PANEL_RULES = {
    "/health": {"GET"},
    "/admin": {"GET"},
    "/api/login": {"POST"},
    "/api/logout": {"POST"},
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
}

def create_panel_homologation_app(client):
    if os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes":
        raise RuntimeError("Panel preview disabled")
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Real homologation requires real isolated database")
    verify_private_database(client)
    app = create_app(client)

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
