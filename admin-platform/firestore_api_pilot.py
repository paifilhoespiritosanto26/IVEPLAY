"""Isolated Flask API for emulator integration tests; not production entrypoint."""
import os
from flask import Flask, request, jsonify
from google.cloud import firestore
import firestore_auth as auth
import firestore_devices as devices

def create_app(client):
    app=Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"]=32768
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
        return jsonify(auth.login(client,d.get("username"),d.get("password")))
    @app.post("/api/logout")
    def logout():
        auth.logout(client,token())
        return "",204
    @app.post("/api/panels")
    def panel():
        d=body()
        return jsonify(auth.create_panel(client,token(),d.get("username"),d.get("password"),d.get("role"),d.get("days"))),201
    @app.post("/api/device/register")
    def register():
        d=body()
        return jsonify(devices.register(client,d.get("app"),d.get("device_key"))),201
    @app.get("/api/device/<ident>")
    def status(ident):
        return jsonify(devices.status(client,ident,token()))
    @app.post("/api/device/<ident>/trial")
    def trial(ident):
        return jsonify(devices.trial(client,ident,token()))
    @app.post("/api/device/<ident>/claim-code")
    def pairing(ident):
        return jsonify(devices.claim_code(client,ident,token()))
    @app.post("/api/clients/claim")
    def claim():
        d=body()
        return jsonify(devices.claim(client,token(),d.get("app"),d.get("mac"),d.get("claim_code")))
    @app.patch("/api/clients/<ident>")
    def blocked(ident):
        d=body()
        return jsonify(devices.set_blocked(client,token(),ident,d.get("blocked")))
    return app

def emulator_app():
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Emulator required; production deployment disabled")
    project=os.environ.get("GOOGLE_CLOUD_PROJECT","demo-iveplay")
    if not project.startswith("demo-"):
        raise RuntimeError("Use a disposable demo project")
    return create_app(firestore.Client(project=project))
