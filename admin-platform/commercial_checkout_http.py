"""MAC portal. Legacy routes only recover or consult previously issued payments."""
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

    @app.post(PREFIX+"/mp-webhook")
    def mp_webhook():
        from mp_order_notice import receive
        return receive(repository,request,os.environ,int(clock()))

    @app.post(PREFIX+"/device-status")
    def device_status():
        data=body(("installation_id",))
        device_id = ident(data["installation_id"])
        secret = bearer(r"[a-f0-9]{64}")
        try:
            return jsonify(repository.read_native_status(device_id, secret))
        except DeviceError:
            from panel_registry import customer_service
            if customer_service():
                raise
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
        return jsonify(**repository.redeem_ticket(token),provider="mercadopago",sales_open=mp_enabled())

    def mp_enabled():
        from mp_activation import enabled as available
        return available(os.environ)

    @app.post(PREFIX+"/seller-code")
    def seller_code():
        from reseller_codes import customer_choice, ChoiceError
        data=body(("installation_id","action","challenge"))
        session=bearer(r"[A-Za-z0-9_-]{43}")
        try:
            return jsonify(customer_choice(repository,ident(data["installation_id"]),session,
                                           data["action"],data["challenge"]))
        except ChoiceError as exc:
            return jsonify(error=exc.reason),409

    @app.post(PREFIX+"/mp-checkout")
    @app.post(PREFIX+"/mp-status")
    def mp_purchase():
        from mp_activation import begin, portal
        from mp_orders import Unavailable
        if not mp_enabled():
            return jsonify(error="sales_closed"),503
        create = request.path.endswith("/mp-checkout")
        data=body(("installation_id","months","email") if create else ("installation_id",))
        device_id=ident(data["installation_id"])
        session=bearer(r"[A-Za-z0-9_-]{43}")
        seller=os.environ["MP_PRODUCTION_SELLER_ID"]
        try:
            if os.getenv("IVEPLAY_MP_RESELLER_CHECKOUT") == "yes":
                from mp_merchants import resolve_session
                seller = resolve_session(repository, device_id, session)
            if create:
                _,details=begin(repository,device_id,session,data["months"],data["email"],seller,int(clock()),pix=True)
                return jsonify(status="pending",months=data["months"],**details)
            return jsonify(portal(repository,device_id,session,seller,int(clock())))
        except Unavailable:
            return jsonify(error="order_unavailable"),409

    @app.post(PREFIX+"/order")
    @app.post(PREFIX+"/charge")
    def retired_checkout():
        # Reject stale pages as well as direct submissions, before any side effects.
        return jsonify(error="checkout_retired",provider="mercadopago"),410

    def checkout_args():
        data=body(("order_id","installation_id"))
        return order(data["order_id"]),ident(data["installation_id"]),bearer(r"[A-Za-z0-9_-]{43}")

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

    return app
