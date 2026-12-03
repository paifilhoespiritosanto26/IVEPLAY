"""Public hosting readiness probe. No database, credentials or device operations."""
from flask import Flask, jsonify
app = Flask(__name__, static_folder=None)

@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

@app.get("/health")
def health():
    return jsonify(ok=True, mode="hosting-probe", activation_ready=False)

@app.get("/")
def root():
    return jsonify(service="IVEPLAY", activation_ready=False), 503
