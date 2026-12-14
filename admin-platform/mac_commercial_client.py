"""Explicit commercial Firestore client factory, not called by hosting entrypoint.

Uses a separate credential file. Never falls back to the homologation client,
application default credentials or the original project's default database.
"""
import os
import re
from google.cloud import firestore
from google.oauth2 import service_account
from mac_commercial_preflight import verify_commercial_configuration


def create_commercial_client():
    env = os.environ
    if env.get("IVEPLAY_COMMERCIAL_MAC_ENABLED") != "yes" or env.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Commercial client disabled")
    project = env.get("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT", "")
    database = env.get("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE", "")
    email = env.get("IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT", "")
    if (not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",project)
            or project.startswith("demo-")
            or not (re.fullmatch(r"[a-z][a-z0-9-]{2,61}[a-z0-9]",database)
                    or (project == "iveplay-fbbac" and database == "(default)"))
            or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]@"+re.escape(project)+r"\.iam\.gserviceaccount\.com",email)
            or email == "iveplay-render@iveplay.iam.gserviceaccount.com"
            or env.get("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT") != "production"):
        raise RuntimeError("Explicit separate commercial configuration required")
    credentials = service_account.Credentials.from_service_account_file(
        "/etc/secrets/iveplay-commercial-firestore.json")
    if credentials.project_id != project or credentials.service_account_email != email:
        raise RuntimeError("Unexpected commercial credential")
    client = firestore.Client(project=project,database=database,credentials=credentials)
    try:
        verify_commercial_configuration(env,client)
        return client
    except Exception:
        client.close()
        raise
