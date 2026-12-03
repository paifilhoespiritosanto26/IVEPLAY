"""Fail-closed configuration preflight for the future private PRO pilot.

This module does not start a web application or enable real device routes.
"""
import os
from firestore_private_enrollment import validate_enrollment_hash
from firestore_homologation_preflight import verify_environment

def private_configuration():
    if os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") != "yes":
        raise RuntimeError("Private pilot disabled")
    if os.environ.get("IVEPLAY_HOMOLOGATION_WRITE_TEST") != "no":
        raise RuntimeError("Synthetic startup write must be disabled")
    project, database = verify_environment()
    if (project, database) != ("iveplay", "(default)"):
        raise RuntimeError("Unexpected pilot database")
    return validate_enrollment_hash(os.environ.get("IVEPLAY_PRIVATE_PRO_KEY_HASH"))

def verify_private_database(client):
    if client.project != "iveplay" or getattr(client, "_database_string", None) != "projects/iveplay/databases/(default)":
        raise RuntimeError("Unexpected client database")
    marker = client.collection("system").document("homologation_guard").get(timeout=10,retry=None).to_dict()
    if marker != {"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True} or marker.get("synthetic_data_only") is not True:
        raise RuntimeError("Invalid pilot guard")
    budget = client.collection("system").document("private_pilot_budget_v1").get(timeout=10,retry=None).to_dict()
    if not isinstance(budget,dict):
        raise RuntimeError("Pilot budget document missing")
    if budget.get("enabled") is not True:
        raise RuntimeError("Pilot budget enabled flag invalid")
    if type(budget.get("remaining")) is not int:
        raise RuntimeError("Pilot budget remaining type invalid")
    if not 1 <= budget["remaining"] <= 2000:
        raise RuntimeError("Pilot budget remaining outside allowed range")
