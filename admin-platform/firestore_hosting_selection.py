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
    try:
        private_configuration()
        credentials = service_account.Credentials.from_service_account_file("/etc/secrets/firebase-service-account.json")
        if credentials.project_id != "iveplay" or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
            raise RuntimeError("Unexpected pilot credential")
        client = firestore.Client(project="iveplay",database="(default)",credentials=credentials)
        return create_private_device_app(client)
    except Exception as exc:
        if client is not None:
            client.close()
        probe_app.logger.warning("Private pilot refused: %s",type(exc).__name__)
        return probe_app
