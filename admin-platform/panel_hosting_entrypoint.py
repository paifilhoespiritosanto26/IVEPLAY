"""Separate guarded WSGI entrypoint for administrative homologation."""
import logging
from flask import Flask, jsonify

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


def _attach_mac_portal(app, client):
    """Opt-in same-host homologation; retain all original device guards."""
    import os
    if os.environ.get("IVEPLAY_PANEL_MAC_PORTAL_ENABLED") != "yes":
        return
    if (os.environ.get("IVEPLAY_PRIVATE_REGISTRATION_ONLY") != "yes"
            or os.environ.get("IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED") != "yes"
            or os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no") != "no"):
        logger.warning("Same-host MAC portal not enabled: pilot scope missing")
        return
    try:
        from firestore_device_surface import create_private_device_app
        device_app = create_private_device_app(client)
        rules = {rule.rule for rule in device_app.url_map.iter_rules()}
        if not {"/activation-preview", "/activation-checkout",
                "/api/activation-checkout/quote"}.issubset(rules):
            raise RuntimeError("Checkout routes unavailable")
    except Exception as exc:
        logger.warning("Same-host MAC portal unavailable (%s)", type(exc).__name__)
        return
    panel_wsgi = app.wsgi_app

    def dispatch(environ, start_response):
        if _mac_portal_route(environ.get("REQUEST_METHOD", ""), environ.get("PATH_INFO", "")):
            return device_app.wsgi_app(environ, start_response)
        return panel_wsgi(environ, start_response)

    app.wsgi_app = dispatch
    logger.info("Same-host MAC homologation portal attached")

def build_app():
    from panel_icons import build_icons
    build_icons()
    from google.oauth2 import service_account
    from google.cloud import firestore
    import os
    if os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes":
        raise RuntimeError("Panel preview disabled")
    from firestore_homologation_preflight import verify_environment
    if verify_environment() != ("iveplay", "(default)"):
        raise RuntimeError("Unexpected homologation database")
    credentials = service_account.Credentials.from_service_account_file(
        "/etc/secrets/firebase-service-account.json")
    if credentials.project_id != "iveplay" or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
        raise RuntimeError("Unexpected homologation credential")
    client = firestore.Client(project="iveplay", database="(default)", credentials=credentials)
    try:
        app = create_panel_homologation_app(client)
        _attach_mac_portal(app, client)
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
