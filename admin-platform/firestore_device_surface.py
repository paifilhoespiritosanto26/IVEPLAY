"""Restricted device-only HTTP surface for homologation design.

Emulator by default; real private factory requires explicit preflight. No administrative,
payment, referral, or production startup routes are exposed.
"""
import os
from flask import Flask, request, jsonify
from google.cloud import firestore
import firestore_devices as devices
from firestore_streaming_offer import device_offer
from firestore_device_limit import reserve
from firestore_pilot_budget import PilotBudget
from firestore_persistent_pilot_budget import PersistentPilotBudget, reserve_block

from firestore_private_enrollment import validate_enrollment_hash, enrolled_key, enrolled_registration

def create_device_app(client, *, persistent=False, enrollment_hash=None):
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
        raise RuntimeError("Disposable emulator required")
    return _build_device_app(client, persistent=persistent, enrollment_hash=enrollment_hash)


def create_private_device_app(client):
    from firestore_private_preflight import private_configuration, verify_private_database
    enrollment_hash = private_configuration()
    verify_private_database(client)
    rotation = os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no")
    if rotation not in ("yes", "no"):
        raise RuntimeError("Invalid rotation flag")
    if rotation == "yes":
        old_hash = validate_enrollment_hash(os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_FROM_HASH"))
        mac = os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_MAC")
        devices.rotate_private_pilot_key(client, old_hash, enrollment_hash, mac)
    return _build_device_app(client, persistent=True, enrollment_hash=enrollment_hash, private=True)


def _build_device_app(client, *, persistent, enrollment_hash, private=False):
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 4096

    if enrollment_hash is not None:
        enrollment_hash = validate_enrollment_hash(enrollment_hash)
        if not persistent:
            raise RuntimeError("Restricted enrollment requires persistent budget")
    budget = PilotBudget()
    persistent_budget = PersistentPilotBudget(lambda: reserve_block(client)) if persistent else None
    costs = {"register": 12, "status": 2, "trial": 12, "claim_code": 8, "offer": 6, "recovery_identity": 4, "issue_recovery": 8, "redeem_recovery": 16}

    @app.before_request
    def admission():
        cost = costs.get(request.endpoint)
        if cost is not None and enrollment_hash is not None:
            if request.endpoint == "register":
                authorized = enrolled_registration(request.get_json(silent=True), enrollment_hash)
            else:
                header = request.headers.get("Authorization", "")
                authorized = header.startswith("Bearer ") and enrolled_key(header[7:], enrollment_hash)
            if not authorized:
                return jsonify(error="Pilot enrollment required"), 403
        if cost is not None and (not budget.reserve(cost) or
                                 (persistent_budget is not None and not persistent_budget.reserve(cost))):
            response = jsonify(error="Pilot admission limit reached")
            response.headers["Retry-After"] = "60"
            return response, 429

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.errorhandler(devices.DeviceError)
    @app.errorhandler(ValueError)
    def invalid(_):
        return jsonify(error="Invalid operation"), 400

    def key():
        value = request.headers.get("Authorization", "")
        if not value.startswith("Bearer "):
            raise devices.DeviceError("Missing credentials")
        secret = value[7:]
        devices.validate_key(secret)
        return secret

    @app.get("/health")
    def health():
        return jsonify(ok=True, mode="homologation" if private else "device-emulator")

    def limited(operation):
        allowed, retry = reserve(client, operation, request.remote_addr)
        if not allowed:
            response = jsonify(error="Too many requests")
            response.headers["Retry-After"] = str(retry)
            return response, 429
        return None

    @app.post("/api/device/register")
    def register():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"app", "device_key"}:
            raise ValueError("Invalid registration")
        denied = limited("register")
        if denied is not None:
            return denied
        return jsonify(devices.register(client, data["app"], data["device_key"])), 201

    @app.get("/api/device/<ident>")
    def status(ident):
        return jsonify(devices.status(client, ident, key()))

    @app.post("/api/device/<ident>/trial")
    def trial(ident):
        secret = key()
        denied = limited("trial")
        if denied is not None:
            return denied
        return jsonify(devices.trial(client, ident, secret))

    @app.post("/api/device/<ident>/claim-code")
    def claim_code(ident):
        secret = key()
        denied = limited("pair")
        if denied is not None:
            return denied
        return jsonify(devices.claim_code(client, ident, secret))

    @app.get("/api/device/<ident>/recovery-identity")
    def recovery_identity(ident):
        return jsonify(devices.recovered_identity(client, ident, key()))

    # Self-service recovery is emulator-only until enrollment and abuse controls
    # have been independently validated. Never bypass the private pilot allowlist.
    if not private and enrollment_hash is None:
        @app.post("/api/device/<ident>/recovery-code")
        def issue_recovery(ident):
            secret = key()
            denied = limited("pair")
            if denied is not None:
                return denied
            return jsonify(devices.issue_recovery_secret(client, ident, secret))

        @app.post("/api/device/recover")
        def redeem_recovery():
            secret = key()
            data = request.get_json(silent=True)
            if not isinstance(data, dict) or set(data) != {"app", "mac", "recovery_code"}:
                raise ValueError("Invalid recovery request")
            denied = limited("register")
            if denied is not None:
                return denied
            return jsonify(devices.redeem_recovery_secret(client, data["app"], data["mac"], data["recovery_code"], secret))

    @app.get("/api/device/<ident>/streaming-offer")
    def offer(ident):
        if private:
            # No seller hierarchy traversal or payment offers in the first pilot.
            devices.status(client, ident, key())
            return jsonify(enabled=False, trial_available=False, subscription_available=False)
        return jsonify(device_offer(client, ident, key()))

    @app.get("/activation-preview")
    def activation_preview():
        # Static, read-only preview. No device lookup, credentials or payments.
        if not private:
            return "", 404
        return """<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>IVEPLAY | Portal de homologação</title>
<style>body{background:#101510;color:#edf5ed;font:16px system-ui;margin:0;padding:24px}main{max-width:540px;margin:40px auto;border:1px solid #79c94d;border-radius:16px;padding:24px}h1{color:#a4ef70}p{line-height:1.6}small{color:#b8c5b8}</style>
</head><body><main><small>CHEF FUNDADOR • Ambiente de teste</small>
<h1>Portal de ativação IVEPLAY</h1>
<p>Prévia de homologação. A consulta de licença permanece disponível no aplicativo.</p>
<p>Nesta etapa não são realizadas cobranças, ativações, alterações de cadastro ou coleta de credenciais.</p>
</main></body></html>""", 200, {"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}

    @app.get("/api/device/portal-config")
    def portal():
        # Explicit opt-in, fixed HTTPS preview only; never advertise a payment URL.
        preview_enabled = private and os.environ.get("IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED") == "yes"
        portal_url = "https://iveplay-activation-homologacao.onrender.com/activation-preview" if preview_enabled else ""
        return jsonify(portal_url=portal_url, customer_recovery_enabled=not private and enrollment_hash is None)

    return app


def emulator_app():
    host = os.environ.get("FIRESTORE_EMULATOR_HOST")
    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "demo-iveplay")
    if not host or not project.startswith("demo-"):
        raise RuntimeError("Disposable emulator required")
    return create_device_app(firestore.Client(project=project))
