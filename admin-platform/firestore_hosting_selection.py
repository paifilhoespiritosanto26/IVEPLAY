"""Explicitly gated hosting selection. Disabled mode keeps existing probe."""
import os
from google.cloud import firestore
from google.oauth2 import service_account

def select_app(probe_app):
    if os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") != "yes":
        return probe_app
    from firestore_private_preflight import private_configuration
    from firestore_device_surface import create_private_device_app
    client = None
    stage = "configuration"
    try:
        private_configuration()
        stage = "credential"
        credentials = service_account.Credentials.from_service_account_file("/etc/secrets/firebase-service-account.json")
        if credentials.project_id != "iveplay" or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
            raise RuntimeError("Unexpected pilot credential")
        stage = "client"
        client = firestore.Client(project="iveplay",database="(default)",credentials=credentials)
        stage = "database_preflight"
        private_app = create_private_device_app(client)
        if os.environ.get("IVEPLAY_PRIVATE_APP_CHECK_PROBE", "no") != "no":
            try:
                from firestore_app_check_probe import attach_configured_private_probe
                attach_configured_private_probe(private_app, client)
            except Exception as exc:
                # Diagnostic failures must not disrupt existing device licenses.
                probe_app.logger.warning("App Check diagnostic unavailable: %s", type(exc).__name__)
        return private_app
    except Exception as exc:
        if client is not None:
            client.close()
        safe_reasons = {"Unexpected client database", "Invalid pilot guard", "Pilot budget not available", "Pilot budget document missing", "Pilot budget enabled flag invalid", "Pilot budget remaining type invalid", "Pilot budget remaining outside allowed range", "Unexpected pilot credential", "Private pilot disabled", "Synthetic startup write must be disabled", "Unexpected pilot database", "Explicit real homologation project required", "Explicit homologation database required", "Administrator must confirm isolated test project and billing disabled", "Real homologation must not use an emulator"}
        reason = str(exc) if type(exc) is RuntimeError and str(exc) in safe_reasons else type(exc).__name__
        probe_app.logger.warning("Private pilot refused: stage=%s reason=%s",stage,reason)
        return probe_app
