"""Hosting and one-time read-only Firestore connectivity probe; no activation."""
import os
from flask import Flask, jsonify
app = Flask(__name__, static_folder=None)

def check_firestore():
    if os.environ.get("IVEPLAY_READONLY_PROBE") != "yes":
        return "disabled"
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        return "configuration_error"
    try:
        from google.cloud import firestore
        from google.oauth2 import service_account
    except ImportError:
        return "dependency_missing"
    client = None
    try:
        credentials = service_account.Credentials.from_service_account_file(
            "/etc/secrets/firebase-service-account.json")
        if credentials.project_id != "iveplay" or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
            return "configuration_error"
        client = firestore.Client(project="iveplay", database="(default)", credentials=credentials)
        client.collection("system").document("homologation_guard").get(timeout=10, retry=None)
        return "read_verified"
    except Exception:
        return "read_failed"
    finally:
        if client is not None:
            client.close()

# Once per process, not per public request. Never disclose credentials or errors.
firestore_status = check_firestore()

@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

@app.get("/health")
def health():
    return jsonify(ok=True, mode="hosting-probe", activation_ready=False, firestore=firestore_status)

@app.get("/")
def root():
    return jsonify(service="IVEPLAY", activation_ready=False), 503
