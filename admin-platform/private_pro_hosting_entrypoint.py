"""Opt-in, fail-closed WSGI entrypoint for PRO-only private device homologation.

Do not point Render at this module before explicit preflight and staging approval.
No panel, administrator, or public enrollment application is mounted.
"""
import os

def create_app():
    if os.environ.get("IVEPLAY_PRO_DEVICE_HOST_ENABLED") != "yes":
        raise RuntimeError("PRO device hosting disabled")
    if os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") != "yes":
        raise RuntimeError("Private pilot must be enabled")
    if os.environ.get("IVEPLAY_HOMOLOGATION_PROJECT") != "iveplay":
        raise RuntimeError("Unexpected homologation project")
    if os.environ.get("IVEPLAY_HOMOLOGATION_DATABASE") != "(default)":
        raise RuntimeError("Unexpected homologation database")
    if os.environ.get("IVEPLAY_HOMOLOGATION_CONFIRMED") != "yes":
        raise RuntimeError("Homologation must be explicitly confirmed")
    if os.environ.get("IVEPLAY_HOMOLOGATION_WRITE_TEST") != "no":
        raise RuntimeError("Synthetic startup writes must be disabled")
    if os.environ.get("IVEPLAY_PRIVATE_REGISTRATION_ONLY") != "yes":
        raise RuntimeError("Registration-only pilot required")
    if os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no") != "no":
        raise RuntimeError("Device rotation must be disabled")
    if os.environ.get("IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED") != "yes":
        raise RuntimeError("MAC checkout routes must be explicitly enabled")
    if os.environ.get("IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED", "no") != "no":
        raise RuntimeError("Legacy PRO recovery must be disabled")
    if os.environ.get("IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID"):
        raise RuntimeError("Legacy PRO recovery identity must be absent")
    for flag in ("IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION",
                 "IVEPLAY_PRIVATE_CLEAN_INSTALL_TRIAL",
                 "IVEPLAY_PRIVATE_REPEAT_CLEAN_TRIAL",
                 "IVEPLAY_PRIVATE_CUSTOMER_TRIAL_PREVIEW",
                 "IVEPLAY_PRIVATE_CUSTOMER_TRIAL_ALL_APPS"):
        if os.environ.get(flag, "no") != "no":
            raise RuntimeError("PRO-only hosting requires disabled trial and multi-app flags")
    for key in ("IVEPLAY_PRIVATE_SCOPED_TRIAL_MAC",
                "IVEPLAY_PRIVATE_ORIGINAL_TRIAL_MAC"):
        if os.environ.get(key):
            raise RuntimeError("PRO-only hosting cannot scope a trial MAC")
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Emulator not allowed in private hosting")

    from google.cloud import firestore
    from google.oauth2 import service_account
    from firestore_device_surface import create_private_device_app

    credentials = service_account.Credentials.from_service_account_file(
        "/etc/secrets/firebase-service-account.json"
    )
    if (credentials.project_id != "iveplay"
            or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com"):
        raise RuntimeError("Unexpected service account")
    client = firestore.Client(project="iveplay", database="(default)", credentials=credentials)
    try:
        app = create_private_device_app(client)
        required = {"/api/device/register", "/api/device/portal-config",
                    "/api/device/<ident>", "/api/device/<ident>/activation-ticket",
                    "/activation-checkout"}
        if not required.issubset({rule.rule for rule in app.url_map.iter_rules()}):
            raise RuntimeError("Required PRO device routes unavailable")
        return app
    except Exception:
        client.close()
        raise
