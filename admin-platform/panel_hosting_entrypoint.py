"""Separate guarded WSGI entrypoint for administrative homologation."""
import logging
from flask import Flask, jsonify
import panel_registry as registry

logger = logging.getLogger(__name__)
from firestore_panel_homologation import create_panel_homologation_app


def _mac_portal_route(method, path):
    """Explicit device checkout routes only; never forward enrollment or admin."""
    import re
    if method in ("GET", "HEAD"):
        return (path in ("/activation-preview", "/activation-preview/assets/logo.png",
                         "/activation-preview/assets/background.png", "/activation-checkout",
                         "/activation-checkout.js")
                or re.fullmatch(r"/api/device/[0-9a-f]{32}/activation-quote", path) is not None)
    if method == "POST":
        return (path in ("/api/activation-checkout/quote",
                         "/api/activation-checkout/sandbox-charge",
                         "/api/activation-checkout/sandbox-qr",
                         "/api/activation-checkout/sandbox-status",
                         "/api/activation-checkout/sandbox-complete")
                or re.fullmatch(r"/api/device/[0-9a-f]{32}/activation-ticket", path) is not None)
    return False


def _private_device_route(method, path):
    """Allow only existing guarded device endpoints; never admin or financial mutations."""
    import re
    if method in ("GET", "HEAD"):
        return path == "/api/device/portal-config" or re.fullmatch(r"/api/device/[0-9a-f]{32}(?:/streaming-offer)?", path) is not None
    if method == "POST":
        return path == "/api/device/register"
    return False


def _attach_mac_portal(app, client):
    """Opt-in same-host homologation; retain all original device guards."""
    import os
    if os.environ.get("IVEPLAY_PANEL_MAC_PORTAL_ENABLED") != "yes":
        return
    device_api_enabled = os.environ.get("IVEPLAY_PANEL_DEVICE_API_ENABLED") == "yes"
    if (os.environ.get("IVEPLAY_PRIVATE_REGISTRATION_ONLY") != "yes"
            or os.environ.get("IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED") != "yes"
            or os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no") != "no"):
        logger.warning("Same-host MAC portal not enabled: pilot scope missing")
        return
    try:
        from firestore_device_surface import create_private_device_app
        multi = device_api_enabled and os.environ.get("IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION") == "yes"
        hosted = (multi and not os.environ.get("IVEPLAY_PRIVATE_SCOPED_TRIAL_MAC")
                  and not os.environ.get("IVEPLAY_PRIVATE_ORIGINAL_TRIAL_MAC")
                  and os.environ.get("IVEPLAY_PRIVATE_CUSTOMER_TRIAL_PREVIEW", "no") == "no"
                  and os.environ.get("IVEPLAY_PRIVATE_CLEAN_INSTALL_TRIAL", "no") == "no")
        device_app = create_private_device_app(client, hosted_catalog=hosted)
        if multi:
            device_app.config["CATALOG_FIRST_TRIAL"] = True
        if hosted:
            from firestore_catalog_limits import CatalogLimits
            device_app.extensions["catalog_limits"] = CatalogLimits(client)
            logger.warning("device_admission mode=hosted_catalog_minute")
        rules = {rule.rule for rule in device_app.url_map.iter_rules()}
        required = {"/activation-preview", "/activation-checkout",
                    "/api/activation-checkout/quote"}
        if device_api_enabled:
            required.update({"/activation-checkout.js", "/api/device/<ident>/activation-ticket",
                             "/api/device/register", "/api/device/<ident>",
                             "/api/device/<ident>/streaming-offer",
                             "/api/device/portal-config"})
        if not required.issubset(rules):
            raise RuntimeError("Required device or checkout routes unavailable")
    except Exception as exc:
        logger.warning("Same-host MAC portal unavailable (%s)", type(exc).__name__)
        return
    panel_wsgi = app.wsgi_app
    if hosted and registry.customer_service():
        from founder_rescue import observe
        observe(app, device_app)
    if device_app.config.get("CATALOG_FIRST_TRIAL") is True:
        from catalog_checkout import effective_status, legacy_commercial_status
        if registry.customer_service():
            device_app.extensions["commercial_only_status"] = (
                lambda ident, key: legacy_commercial_status(app, ident, key))
        app.extensions["iveplay_catalog_client"] = client
        device_app.extensions["iveplay_catalog_status"] = (
            lambda ident, key, state: effective_status(app, ident, key, state))

    def dispatch(environ, start_response):
        method, path = environ.get("REQUEST_METHOD", ""), environ.get("PATH_INFO", "")
        if ((not registry.customer_service() and _mac_portal_route(method, path))
                or (device_api_enabled and _private_device_route(method, path))):
            return device_app.wsgi_app(environ, start_response)
        return panel_wsgi(environ, start_response)

    app.wsgi_app = dispatch
    logger.info("Same-host MAC homologation portal attached")


def _attach_mac_visual(app):
    """Read-only visual acceptance page, independent of payment credentials."""
    import os
    from pathlib import Path
    from flask import send_from_directory
    if os.environ.get("IVEPLAY_PANEL_MAC_VISUAL_ENABLED") != "yes":
        return
    visual = Flask("mac_visual", static_folder=None)

    @visual.after_request
    def visual_headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        return response

    @visual.get("/activation-visual/assets/<asset>")
    def asset(asset):
        files = {"logo.png": "logos/ativacao.png", "background.png": "backgrounds/ativacao_fundo.png"}
        if asset not in files:
            return "", 404
        return send_from_directory(Path(__file__).resolve().parent / "static", files[asset], mimetype="image/png")

    @visual.get("/activation-visual")
    def page():
        return """<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>IVEPLAY | Teste visual da ativação MAC</title><style>
:root{color-scheme:dark}*{box-sizing:border-box}body{margin:0;background:#08090c;color:#f7f2ec;font:16px system-ui,sans-serif}
body::before{content:"";position:fixed;inset:0;background:linear-gradient(rgba(8,9,12,.72),rgba(8,9,12,.92)),url('/activation-visual/assets/background.png') center/cover;z-index:-1}
main{max-width:800px;margin:auto;padding:24px 16px}header{text-align:center}header img{width:180px;height:110px;object-fit:contain}h1{font-size:clamp(25px,5vw,34px);margin:10px 0}h1,h2,strong{color:#ffad4b}small,footer,.muted{color:#c7bbb0}section{background:rgba(25,20,17,.97);border:1px solid #a75b22;border-radius:16px;padding:18px;margin:14px 0}h2{font-size:20px;margin:0 0 12px}p{line-height:1.5;margin:8px 0}.notice{border:1px solid #a75b22;border-radius:10px;padding:12px;color:#ffd29a;background:#332014}
.choices{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}fieldset{margin:0;padding:0;border:0}legend{margin-bottom:12px}.plan{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;min-width:0;min-height:176px;border:2px solid #78502d;border-radius:14px;padding:14px 3px;cursor:pointer;text-align:center;background:#211810}.plan:has(input:checked){border-color:#ffbd56;background:#40270e;box-shadow:0 0 14px rgba(255,173,75,.28)}.plan:focus-within{outline:2px solid #ffce80;outline-offset:2px}.plan input{accent-color:#ffad4b;width:20px;height:20px;margin:0}.plan .period{display:flex;flex-direction:column;align-items:center;gap:1px;color:#ffce80;font-weight:800;line-height:1.05}.plan .period-number{font-size:clamp(32px,9vw,48px)}.plan .period-unit{font-size:clamp(12px,3.6vw,18px);letter-spacing:.04em}.plan strong{display:block;width:100%;border-top:1px solid #795127;padding-top:10px;font-size:clamp(19px,5.5vw,32px);font-weight:900;line-height:1.1;white-space:nowrap;color:#ffb647}.total{display:none;font-size:clamp(30px,8vw,42px);font-weight:900;color:#ffbd56}.pay:has(input[value="3"]:checked) .p3,.pay:has(input[value="6"]:checked) .p6,.pay:has(input[value="12"]:checked) .p12{display:block}button{width:100%;padding:14px;border:1px solid #a75b22;border-radius:10px;background:#332014;color:#ffd29a;font:inherit;opacity:.7}footer{text-align:center;font-size:13px;padding:12px}
</style></head><body><main><header><img src="/activation-visual/assets/logo.png" alt="IVEPLAY ATIVAÇÃO"><h1>Portal de ativação IVEPLAY</h1><small>CHEF FUNDADOR • Teste visual</small></header>
<p class="notice" role="status">Demonstração visual no servidor do painel. Não realiza pagamentos, consulta de clientes nem ativação de licenças.</p>
<section><h2>1. Identificação do dispositivo</h2><p>Endereço MAC</p><p class="muted">Será identificado pelo aplicativo através do link seguro de ativação.</p><p>Operação: ativação ou renovação</p></section>
<section class="pay"><h2>2. Escolha seu plano</h2><fieldset><legend>Período da licença</legend><div class="choices"><label class="plan"><input type="radio" name="plan" value="3"><span class="period" aria-label="3 meses"><span class="period-number">3</span><span class="period-unit">MESES</span></span><strong>R$ 5</strong></label><label class="plan"><input type="radio" name="plan" value="6"><span class="period" aria-label="6 meses"><span class="period-number">6</span><span class="period-unit">MESES</span></span><strong>R$ 10</strong></label><label class="plan"><input type="radio" name="plan" value="12" checked><span class="period" aria-label="12 meses"><span class="period-number">12</span><span class="period-unit">MESES</span></span><strong>R$ 20</strong></label></div></fieldset>
<hr style="border:0;border-top:1px solid #78502d;margin:20px 0"><h2>3. Pagamento PIX</h2><p class="total p3">R$ 5,00</p><p class="total p6">R$ 10,00</p><p class="total p12">R$ 20,00</p><button type="button" disabled>Gerar PIX — teste visual</button><p class="muted">A licença somente será liberada após confirmação do pagamento pelo servidor. O PIX permanece desabilitado nesta demonstração.</p></section>
<footer>IVEPLAY • Central de aplicativos</footer></main></body></html>"""

    panel_wsgi = app.wsgi_app
    allowed = {"/activation-visual", "/activation-visual/assets/logo.png",
               "/activation-visual/assets/background.png"}

    def dispatch(environ, start_response):
        if (environ.get("REQUEST_METHOD") in ("GET", "HEAD")
                and environ.get("PATH_INFO") in allowed):
            return visual.wsgi_app(environ, start_response)
        return panel_wsgi(environ, start_response)

    app.wsgi_app = dispatch


def build_app():
    # Stage-only diagnostics: never log environment values, credentials, or database rows.
    logger.warning("panel_startup stage=icons")
    from panel_icons import build_icons
    build_icons()
    from google.oauth2 import service_account
    from google.cloud import firestore
    import os
    logger.warning("panel_startup stage=preview_gate")
    if not registry.customer_service() and os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes":
        raise RuntimeError("Panel preview disabled")
    logger.warning("panel_startup stage=environment_guard")
    from firestore_homologation_preflight import verify_environment
    if (registry.environment() if registry.customer_service() else verify_environment()) != ("iveplay", "(default)"):
        raise RuntimeError("Unexpected homologation database")
    logger.warning("panel_startup stage=credential_file")
    credentials = service_account.Credentials.from_service_account_file(
        "/etc/secrets/firebase-service-account.json")
    if credentials.project_id != "iveplay" or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
        raise RuntimeError("Unexpected homologation credential")
    logger.warning("panel_startup stage=firestore_client")
    client = firestore.Client(project="iveplay", database="(default)", credentials=credentials)
    try:
        logger.warning("panel_startup stage=private_database_guard")
        app = create_panel_homologation_app(client)
        logger.warning("panel_startup stage=panel_ready")
        _attach_mac_portal(app, client)
        if registry.customer_service():
            if app.extensions.get("iveplay_catalog_client") is not client:
                raise RuntimeError("Production device endpoints missing")
            registry.protect(app)
            try:
                from service_monitor import install
                install(app, client)
            except Exception:
                logger.warning("panel_monitor mount_failed")
        else:
            _attach_mac_visual(app)
        try:
            import stream_auto
            app.extensions["stream_pix_wake"] = lambda oid,seller: stream_auto.wake(client,oid,seller)
            stream_auto.defer_start(client, app)
        except Exception:
            logger.warning("stream_scheduler unavailable=mount")
        # Optional read-only commercial connection diagnostic. Never block the panel.
        if registry.customer_service():
            logger.warning("registry_runtime customer_service=true simulations=disabled")
        elif os.environ.get("IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED") == "yes":
            try:
                from mac_commercial_connection_check import check_commercial_connection
                check_commercial_connection(provision=True)
            except Exception as exc:
                logger.warning("commercial_connection startup_failed type=%s",type(exc).__name__)
        elif os.environ.get("IVEPLAY_COMMERCIAL_PROVISION_CHECK_ENABLED") == "yes":
            try:
                from commercial_provision_check import check_provisioning
                check_provisioning()
            except Exception as exc:
                logger.warning("commercial_provision status=failed type=%s",type(exc).__name__)
        if os.environ.get("IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED") == "yes":
            try:
                from commercial_inbox_scheduler import defer_commercial_runtime
                defer_commercial_runtime(app)
            except Exception as exc:
                logger.warning("Commercial runtime unavailable (%s)", type(exc).__name__)
        try:
            from subscription_reminder_scheduler import start_scheduler
            if start_scheduler():
                logger.info("Internal reminder scheduler started")
        except Exception as exc:
            logger.warning("Internal reminder scheduler unavailable (%s)", type(exc).__name__)
        return app
    except Exception:
        client.close()
        raise

def unavailable_app():
    app = Flask(__name__, static_folder=None)
    @app.get("/health")
    def health():
        return jsonify(ok=False, mode="panel-unavailable"), 503
    return app

def select_app():
    try:
        return build_app()
    except Exception as exc:
        # Never log exception messages: they may contain credential or database details.
        logger.warning("Administrative preview unavailable (%s)", type(exc).__name__)
        return unavailable_app()
