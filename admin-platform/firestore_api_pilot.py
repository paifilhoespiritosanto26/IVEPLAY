"""Isolated Flask API for emulator integration tests; not production entrypoint."""
import os
import re
import time
from flask import Flask, request, jsonify
from google.cloud import firestore
import firestore_auth as auth
import firestore_devices as devices
from firestore_activation import activate_annual, ActivationError
from firestore_credits import transfer_credits
from firestore_plans import grant_monthly_plan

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
    @app.errorhandler(ActivationError)
    def financial_error(error):
        return jsonify(error="Financial operation denied"),409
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
            return dict(balance=w.get("balance",0),unlimited=actor["role"]=="super_admin" or (w.get("unlimited_until") or 0)>t,unlimited_until=w.get("unlimited_until"),activation_days=365)
        return jsonify(read(client.transaction()))
    @app.post("/api/credits/transfer")
    def transfer():
        actor=account_id()
        d=body()
        return jsonify(transfer_credits(client,actor,identifier(d.get("target_id")),d.get("quantity"),d.get("request_id")))
    @app.post("/api/subscriptions/<ident>")
    def subscription(ident):
        actor=account_id()
        d=body()
        return jsonify(grant_monthly_plan(client,actor,identifier(ident),d.get("request_id"),d.get("monthly_price_cents",0)))
    @app.post("/api/clients/<ident>/activate")
    def activate(ident):
        actor=account_id()
        d=body()
        return jsonify(activate_annual(client,actor,identifier(ident),d.get("request_id"),d.get("sale_cents",0),d.get("cost_cents",0)))
    return app

def emulator_app():
    if not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Emulator required; production deployment disabled")
    project=os.environ.get("GOOGLE_CLOUD_PROJECT","demo-iveplay")
    if not project.startswith("demo-"):
        raise RuntimeError("Use a disposable demo project")
    return create_app(firestore.Client(project=project))
