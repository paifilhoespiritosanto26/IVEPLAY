"""Fail-closed configuration preflight for the future private PRO pilot.

This module does not start a web application or enable real device routes.
"""
import os
from firestore_private_enrollment import validate_enrollment_hash
from firestore_homologation_preflight import verify_environment

def private_configuration():
    import panel_registry as registry
    if registry.customer_service():
        registry.environment()
        if (os.environ.get("IVEPLAY_PRIVATE_REGISTRATION_ONLY") != "yes"
                or os.environ.get("IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION") != "yes"):
            raise RuntimeError("Verified registration required")
        return None
    if os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") != "yes":
        raise RuntimeError("Private pilot disabled")
    if os.environ.get("IVEPLAY_HOMOLOGATION_WRITE_TEST") != "no":
        raise RuntimeError("Synthetic startup write must be disabled")
    project, database = verify_environment()
    if (project, database) != ("iveplay", "(default)"):
        raise RuntimeError("Unexpected pilot database")
    return validate_enrollment_hash(os.environ.get("IVEPLAY_PRIVATE_PRO_KEY_HASH"))

def private_recovery_anchor_configuration():
    """Opt-in recovery scope; default deployment remains unchanged."""
    import re
    flag = os.environ.get("IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED", "no")
    ident = os.environ.get("IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID")
    if flag not in ("yes", "no"):
        raise RuntimeError("Invalid private recovery flag")
    if flag == "no":
        if ident:
            raise RuntimeError("Recovery scope requires explicit opt-in")
        return None
    if os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") != "yes":
        raise RuntimeError("Private pilot required")
    if os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no") != "no":
        raise RuntimeError("Recovery and operator rotation are mutually exclusive")
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
        raise RuntimeError("Invalid private recovery scope")
    return ident

def verify_private_database(client, *, panel_only=False, hosted_catalog=False):
    if client.project != "iveplay" or getattr(client, "_database_string", None) != "projects/iveplay/databases/(default)":
        raise RuntimeError("Unexpected client database")
    import logging
    logger = logging.getLogger(__name__)
    import panel_registry as registry
    if registry.customer_service():
        registry.environment()
        if not (panel_only or hosted_catalog):
            raise RuntimeError("Private pilot disabled on the production panel")
        mode = registry.check(client)
        logger.warning("registry_guard verified=%s", mode)
        return
    logger.warning("private_guard stage=homologation_marker")
    marker = client.collection("system").document("homologation_guard").get(timeout=10,retry=None).to_dict()
    if marker != {"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True} or marker.get("synthetic_data_only") is not True:
        raise RuntimeError("Invalid pilot guard")
    logger.warning("private_guard stage=pilot_budget")
    budget = client.collection("system").document("private_pilot_budget_v1").get(timeout=10,retry=None).to_dict()
    if not isinstance(budget,dict):
        logger.warning("private_guard rejected=missing_or_nonobject")
        raise RuntimeError("Pilot budget document missing")
    if budget.get("enabled") is not True:
        logger.warning("private_guard rejected=disabled")
        raise RuntimeError("Pilot budget enabled flag invalid")
    if type(budget.get("remaining")) is not int:
        logger.warning("private_guard rejected=remaining_type")
        raise RuntimeError("Pilot budget remaining type invalid")
    # The device quota is prepaid by reserve_block. It is not panel or wallet credit.
    # Hosted apps have their own atomic, renewable limits. Never replenish
    # the restricted pilot or ignore its operator-controlled enabled flag.
    if (panel_only is True or hosted_catalog is True) and budget["remaining"] == 0:
        logger.warning("private_guard stage=verified scope=%s device_budget_exhausted",
                       "catalog" if hosted_catalog else "panel_only")
        return
    if not 1 <= budget["remaining"] <= 2000:
        logger.warning("private_guard rejected=remaining_range project=%s database=default collection=system document=private_pilot_budget_v1 remaining=%d", client.project, budget["remaining"])
        raise RuntimeError("Pilot budget remaining outside allowed range")
    logger.warning("private_guard stage=verified")
