"""Separate guarded WSGI entrypoint for administrative homologation."""
import logging
from flask import Flask, jsonify

logger = logging.getLogger(__name__)
from firestore_panel_homologation import create_panel_homologation_app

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
