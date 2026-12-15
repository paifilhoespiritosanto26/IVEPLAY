"""Standalone commercial webhook intake, not mounted on the hosted panel.

Only records an authenticated candidate in the dedicated commercial inbox.
No provider requests, license changes, balance changes or customer data.
Do not publish until the commercial reconciliation worker is available.
"""
import os
import time
from flask import Flask, jsonify, request
from google.cloud import firestore
from mac_commercial_preflight import verify_commercial_configuration
from mac_production_event_plan import (
    MacEventError, plan_mac_received_event, plan_mac_event_admission,
)


def create_commercial_webhook_app(client):
    verify_commercial_configuration(os.environ, client)
    token = os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN", "")
    # Validate the independent webhook secret before exposing any routes.
    try:
        plan_mac_received_event({"id":"startup","event":"IGNORED"}, token, token, 1)
    except MacEventError:
        raise RuntimeError("Commercial webhook token not configured") from None
    if token in tuple(os.environ.get(k) for k in (
            "ASAAS_WEBHOOK_TOKEN","ASAAS_API_KEY",
            "IVEPLAY_COMMERCIAL_ASAAS_READ_KEY","IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY")):
        raise RuntimeError("Commercial webhook requires its own token")
    if os.environ.get("IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED") != "yes":
        raise RuntimeError("Commercial webhook disabled")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 128 * 1024

    @app.after_request
    def no_store(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.post("/api/asaas/commercial/webhook")
    def webhook():
        # An already-mounted app must fail closed if its configuration changes.
        if (os.environ.get("IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED") != "yes"
                or os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN") != token
                or token in tuple(os.environ.get(k) for k in (
                    "ASAAS_WEBHOOK_TOKEN","ASAAS_API_KEY",
                    "IVEPLAY_COMMERCIAL_ASAAS_READ_KEY","IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY"))):
            return jsonify(status="retry"), 503
        try:
            candidate = plan_mac_received_event(
                request.get_json(silent=True),
                request.headers.get("asaas-access-token"), token, int(time.time()))
        except MacEventError:
            return jsonify(status="rejected"), 400
        if candidate is None:
            return jsonify(status="ignored")
        key, row = candidate

        @firestore.transactional
        def admit(tx):
            # Recheck the database marker in the write transaction.
            marker = client.collection("system").document("commercial_guard").get(transaction=tx).to_dict()
            synthetic = client.collection("system").document("homologation_guard").get(transaction=tx)
            expected = {"purpose":"iveplay-commercial","project":client.project,
                        "database":os.environ.get("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE"),
                        "synthetic_data_only":False}
            if marker != expected or synthetic.exists:
                raise RuntimeError("Commercial guard changed")
            event_ref = client.collection("commercial_mac_inbox").document(key)
            prior = event_ref.get(transaction=tx).to_dict()
            action = plan_mac_event_admission(row, prior)
            if action == "create":
                tx.create(event_ref, row)
            return action

        try:
            admit(client.transaction())
        except MacEventError:
            return jsonify(status="conflict"), 409
        except Exception:
            # Never disclose the token, payload or database exception.
            return jsonify(status="retry"), 503
        return jsonify(status="accepted")

    return app
