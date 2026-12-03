"""Hosting and guarded Firestore connectivity and optional synthetic write probe; no activation."""
import os
from flask import Flask, jsonify
app = Flask(__name__, static_folder=None)

def check_firestore():
    if os.environ.get("IVEPLAY_READONLY_PROBE") != "yes":
        return "disabled"
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        return "configuration_error"
    try:
        from google.cloud import firestore
        from google.oauth2 import service_account
    except ImportError:
        return "dependency_missing"
    from google.api_core import exceptions as api_errors
    from google.auth import exceptions as auth_errors
    client = None
    stage = "credential"
    try:
        credentials = service_account.Credentials.from_service_account_file(
            "/etc/secrets/firebase-service-account.json")
        if credentials.project_id != "iveplay" or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
            return "configuration_error"
        stage = "connection"
        client = firestore.Client(project="iveplay", database="(default)", credentials=credentials)
        snapshot = client.collection("system").document("homologation_guard").get(timeout=10, retry=None)
        if not snapshot.exists:
            return "guard_missing"
        data = snapshot.to_dict()
        expected = {"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True}
        if data != expected or data.get("synthetic_data_only") is not True:
            return "guard_invalid"
        if os.environ.get("IVEPLAY_HOMOLOGATION_WRITE_TEST") == "yes":
            from firestore_homologation_write_check import check_write
            stage = "synthetic_write"
            if not check_write(client):
                return "write_check_failed"
            return "write_read_cleanup_verified"
        return "guard_verified"
    except FileNotFoundError:
        return "credential_file_missing"
    except (ValueError, auth_errors.MalformedError):
        return "credential_invalid" if stage == "credential" else "configuration_error"
    except auth_errors.RefreshError:
        return "authentication_failed"
    except (api_errors.PermissionDenied, api_errors.Forbidden):
        return "permission_denied"
    except api_errors.NotFound:
        return "database_not_found"
    except (api_errors.DeadlineExceeded, api_errors.ServiceUnavailable, auth_errors.TransportError):
        return "connection_unavailable"
    except api_errors.ResourceExhausted:
        return "quota_exhausted"
    except Exception as exc:
        # Only log the exception type, never exception messages or file contents.
        app.logger.warning("Firestore probe stage=%s exception=%s", stage, type(exc).__name__)
        return "read_failed_" + stage
    finally:
        if client is not None:
            client.close()

# Once per process, not per public request. Never disclose credentials or errors.
firestore_status = check_firestore()

@app.after_request
def headers(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

@app.get("/health")
def health():
    return jsonify(ok=True, mode="hosting-probe", activation_ready=False, firestore=firestore_status)

@app.get("/")
def root():
    return jsonify(service="IVEPLAY", activation_ready=False), 503

# Preserve the current Gunicorn entrypoint; private mode is explicitly opt-in.
if os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") == "yes":
    from firestore_hosting_selection import select_app
    app = select_app(app)
