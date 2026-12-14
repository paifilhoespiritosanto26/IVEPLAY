"""Read-only startup probe for the separately provisioned free commercial project."""
import logging
import os
from google.cloud import firestore
from google.oauth2 import service_account

logger = logging.getLogger(__name__)
PROJECT = "iveplay-fbbac"
DATABASE = "(default)"
ACCOUNT = "iveplay-comercial@iveplay-fbbac.iam.gserviceaccount.com"


def check_commercial_connection(*, provision=False):
    if os.environ.get("IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED") != "yes":
        return "disabled"
    if (os.environ.get("FIRESTORE_EMULATOR_HOST")
            or os.environ.get("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT") != PROJECT
            or os.environ.get("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE") != DATABASE
            or os.environ.get("IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT") != ACCOUNT):
        logger.warning("commercial_connection status=configuration_mismatch")
        return "configuration_mismatch"
    client = None
    stage = "credential"
    try:
        credentials = service_account.Credentials.from_service_account_file(
            "/etc/secrets/iveplay-commercial-firestore.json")
        if credentials.project_id != PROJECT or credentials.service_account_email != ACCOUNT:
            logger.warning("commercial_connection status=credential_mismatch")
            return "credential_mismatch"
        stage = "database"
        client = firestore.Client(project=PROJECT,database=DATABASE,credentials=credentials)
        if (client.project != PROJECT or
                client._database_string != f"projects/{PROJECT}/databases/{DATABASE}"):
            raise RuntimeError("Unexpected client identity")
        stage = "guard"
        system = client.collection("system")
        marker = system.document("commercial_guard").get(timeout=10,retry=None)
        synthetic = system.document("homologation_guard").get(timeout=10,retry=None)
        if (marker.to_dict() != {"purpose":"iveplay-commercial","project":PROJECT,
                                "database":DATABASE,"synthetic_data_only":False}
                or synthetic.exists):
            logger.warning("commercial_connection status=guard_mismatch")
            return "guard_mismatch"
        logger.warning("commercial_connection status=verified")
        if provision:
            try:
                from commercial_provision_check import check_provisioning
                check_provisioning(verified_client=client)
            except Exception as exc:
                logger.warning("commercial_provision status=failed stage=callback type=%s",type(exc).__name__)
        return "verified"
    except Exception as exc:
        logger.warning("commercial_connection status=failed stage=%s type=%s",stage,type(exc).__name__)
        return "failed"
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                logger.warning("commercial_connection close_failed")
