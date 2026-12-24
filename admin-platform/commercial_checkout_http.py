"""Isolated commercial HTTP checkout; intentionally not mounted on the panel."""
import os
import re
import time
from flask import Flask,jsonify,request,send_from_directory
from pathlib import Path
from firestore_devices import DeviceError
from mac_license_transition_preflight import MacTransitionError, PixCostBlocked
from asaas_payment_reconciliation import ReconciliationError
from mac_commercial_checkout import CommercialPixCheckout

PREFIX="/api/commercial/mac"
FLAGS=("IVEPLAY_COMMERCIAL_MAC_ENABLED","IVEPLAY_COMMERCIAL_CHECKOUT_ENABLED",
       "IVEPLAY_COMMERCIAL_BROWSER_HTTP_ENABLED")

def enabled():
    return (not os.environ.get("FIRESTORE_EMULATOR_HOST")
        and os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT")=="production"
        and all(os.environ.get(k)=="yes" for k in FLAGS))

def create_commercial_checkout_app(repository,*,ready,checkout=None,clock=time.time):
    if not enabled():
        raise RuntimeError("Commercial checkout unavailable")
    app=Flask(__name__,static_folder=None)
    app.config["MAX_CONTENT_LENGTH"]=4096
    checkout=checkout if checkout is not None else CommercialPixCheckout(repository)

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"]="no-store"
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["Referrer-Policy"]="no-referrer"
        return response

    @app.before_request
    def gate():
        if not enabled():
            return jsonify(error="commercial_unavailable"),503

    @app.errorhandler(PixCostBlocked)
    def blocked_cost(exc):
        return jsonify(error="pix_cost_blocked"),503

    @app.errorhandler(DeviceError)
    @app.errorhandler(MacTransitionError)
    def unavailable(exc):
        return jsonify(error="checkout_unavailable"),409

    @app.errorhandler(ReconciliationError)
    def reconcile(exc):
        return jsonify(error="payment_requires_reconciliation"),409

    @app.errorhandler(Exception)
    def unexpected(exc):
        from werkzeug.exceptions import HTTPException
        if isinstance(exc,HTTPException):
            return jsonify(error="request_unavailable"),exc.code
        app.logger.warning("Commercial checkout failed (%s)",type(exc).__name__)
        return jsonify(error="commercial_unavailable"),503

    def body(fields):
        data=request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)!=set(fields):
            raise MacTransitionError("Invalid request")
        return data

    def bearer(pattern):
        header=request.headers.get("Authorization","")
        if not re.fullmatch("Bearer "+pattern,header):
            raise MacTransitionError("Invalid credentials")
        return header[7:]

    def ident(value):
        if not isinstance(value,str) or not re.fullmatch(r"[a-f0-9]{32}",value):
            raise MacTransitionError("Invalid installation")
        return value

    def order(value):
        if not isinstance(value,str) or not re.fullmatch(r"[a-f0-9]{64}",value):
            raise MacTransitionError("Invalid order")
        return value

    @app.post(PREFIX+"/device-status")
    def device_status():
        data=body(("installation_id",))
        device_id = ident(data["installation_id"])
        secret = bearer(r"[a-f0-9]{64}")
        try:
            return jsonify(repository.read_native_status(device_id, secret))
        except DeviceError:
            # An operator on this instance must already be waiting for this ID.
            try:
                import ultra_local_proof
                ultra_local_proof.forward(device_id, secret)
            except Exception:
                pass  # Preserve the original denial and never log device secrets.
            if os.environ.get("IVEPLAY_PREMIUM_LOCAL_PROOF_ENABLED") == "yes":
                try:
                    from premium_local_proof import forward
                    forward(device_id, secret)
                except Exception:
                    # Keep original denial, never log proof or request.
                    pass
            raise

    @app.post(PREFIX+"/ticket")
    def ticket():
        data=body(("installation_id",))
        result=repository.issue_ticket(ident(data["installation_id"]),bearer(r"[a-f0-9]{64}"))
        return jsonify(**result,portal_path="/commercial-activation#"+result["ticket"]),201

    @app.post(PREFIX+"/redeem")
    def redeem():
        token=body(("ticket",))["ticket"]
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token):
            raise MacTransitionError("Invalid ticket")
        result=repository.redeem_ticket(token)
        from mp_mac_preview import enabled as preview_enabled
        if preview_enabled():
            result=dict(result,mp_preview=True)
            from mp_mac_sandbox import enabled as sandbox_enabled
            if sandbox_enabled(result["installation_id"]):
                result["mp_test"]=True
        return jsonify(result)

    @app.post(PREFIX+"/mp-preview")
    def mp_preview():
        from mp_mac_preview import enabled as preview_enabled, preview
        if not preview_enabled():
            return jsonify(error="unavailable"),404
        data=body(("installation_id","plan_months"))
        return jsonify(preview(repository,ident(data["installation_id"]),
            bearer(r"[A-Za-z0-9_-]{43}"),data["plan_months"],int(clock())))

    @app.post(PREFIX+"/order")
    def stage():
        data=body(("installation_id","plan_months"))
        months=data["plan_months"]
        if type(months) is not int or months not in (3,6,12):
            raise MacTransitionError("Invalid plan")
        return jsonify(repository.stage(ident(data["installation_id"]),bearer(r"[A-Za-z0-9_-]{43}"),
                                        months,now=int(clock()))),201

    def checkout_args():
        data=body(("order_id","installation_id"))
        return order(data["order_id"]),ident(data["installation_id"]),bearer(r"[A-Za-z0-9_-]{43}")

    @app.post(PREFIX+"/charge")
    def charge():
        if (not ready() or os.environ.get("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED")!="yes"
                or os.environ.get("IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED")!="yes"):
            return jsonify(error="payment_unavailable"),503
        args=checkout_args()
        from mac_commercial_pix_transport import _key
        _key(write=True)
        _key()
        result=checkout.charge(*args)
        return jsonify(order_id=result["order_id"],status=result["status"],access_granted=False)

    @app.post(PREFIX+"/resume")
    def resume():
        if not ready():
            return jsonify(error="payment_unavailable"),503
        result=checkout.recover_known_charge(*checkout_args())
        return jsonify(order_id=result["order_id"],status=result["status"],access_granted=False)

    @app.post(PREFIX+"/qr")
    def qr():
        return jsonify(checkout.read_qr(*checkout_args()))

    @app.post(PREFIX+"/status")
    def status():
        return jsonify(repository.read_status(*checkout_args()))

    static=Path(__file__).resolve().parent/"static"

    @app.get("/commercial-activation")
    def portal():
        response=send_from_directory(static,"commercial-activation.html")
        response.headers["Content-Security-Policy"]=("default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return response

    @app.get("/commercial-activation.js")
    def script():
        return send_from_directory(static,"commercial-activation.js",mimetype="application/javascript")

    @app.get("/commercial-activation/assets/<name>")
    def asset(name):
        files={"logo.png":"logos/ativacao.png","background.png":"backgrounds/ativacao_fundo.png"}
        if name not in files:
            return "",404
        return send_from_directory(static,files[name],mimetype="image/png")

    from mp_mac_sandbox import register
    register(app,repository,body,ident,bearer,clock)
    return app
