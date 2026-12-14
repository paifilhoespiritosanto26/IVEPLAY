"""Read-only, bounded startup probe for commercial provisioning.

Presence of a collection is not proof of a valid seller/device linkage.
Never print document IDs, credentials, payment data or customer records.
"""
import logging
import os
from mac_commercial_client import create_commercial_client
from mac_commercial_preflight import verify_commercial_configuration

logger=logging.getLogger(__name__)
COLLECTIONS=("accounts","installations","commercial_mac_customers",
             "commercial_wallets","credit_wallets")
FLAGS=("IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED","IVEPLAY_COMMERCIAL_WORKER_ENABLED",
       "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED","IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED",
       "IVEPLAY_COMMERCIAL_WEBHOOK_MOUNT_ENABLED","IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED",
       "IVEPLAY_COMMERCIAL_WORKER_READY","IVEPLAY_COMMERCIAL_CHECKOUT_ENABLED",
       "IVEPLAY_COMMERCIAL_BROWSER_HTTP_ENABLED","IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED",
       "IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED","IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED")

def check_provisioning(verified_client=None):
    if not any(os.environ.get(k)=="yes" for k in ("IVEPLAY_COMMERCIAL_PROVISION_CHECK_ENABLED","IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED")):
        return {"status":"disabled"}
    client=verified_client
    stage="connection"
    try:
        if client is None:
            client=create_commercial_client()
            verify_commercial_configuration(os.environ,client)
        else:
            # The startup connection probe has already verified credentials and guard.
            # Recheck the boundary without enabling commercial mutations.
            from mac_commercial_connection_check import PROJECT,DATABASE
            if (os.environ.get("FIRESTORE_EMULATOR_HOST") or client.project!=PROJECT
                    or client._database_string!=f"projects/{PROJECT}/databases/{DATABASE}"):
                raise RuntimeError("Invalid diagnostic database")
            system=client.collection("system")
            marker=system.document("commercial_guard").get(timeout=5,retry=None)
            synthetic=system.document("homologation_guard").get(timeout=5,retry=None)
            if (marker.to_dict()!={"purpose":"iveplay-commercial","project":PROJECT,
                                  "database":DATABASE,"synthetic_data_only":False} or synthetic.exists):
                raise RuntimeError("Invalid diagnostic guard")
        stage="collections"
        presence={}
        for name in COLLECTIONS:
            presence[name]=bool(list(client.collection(name).limit(1).stream(timeout=5,retry=None)))
        stage="configuration"
        missing=[name for name in FLAGS if os.environ.get(name)!="yes"]
        if os.environ.get("IVEPLAY_COMMERCIAL_MAC_ENABLED")!="yes":
            missing.append("IVEPLAY_COMMERCIAL_MAC_ENABLED")
        if os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT")!="production":
            missing.append("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT")
        # Check only presence/format; never call the provider or log secret values.
        for name in ("IVEPLAY_COMMERCIAL_ASAAS_READ_KEY","IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY"):
            if not os.environ.get(name,"").startswith("$aact_prod_"):
                missing.append(name)
        token=os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN","")
        if (not 32<=len(token)<=255 or any(c.isspace() for c in token)
                or token.startswith("$aact_") or token in (os.environ.get("ASAAS_WEBHOOK_TOKEN"),
                os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_READ_KEY"),os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY"))):
            missing.append("IVEPLAY_COMMERCIAL_ASAAS_WEBHOOK_TOKEN")
        result={"status":"checked","collections":presence,"missing_configuration":missing}
        logger.warning("commercial_provision status=checked collections=%s missing_configuration=%s",
                       presence,missing)
        return result
    except Exception as exc:
        logger.warning("commercial_provision status=failed stage=%s type=%s",stage,type(exc).__name__)
        return {"status":"failed"}
    finally:
        if client is not None and verified_client is None:
            try:
                client.close()
            except Exception:
                logger.warning("commercial_provision close_failed")
