"""Read-only commercial database boundary. Not wired to hosted routes.

The existing default Firestore database is reserved for synthetic homologation.
A separate explicitly provisioned named database and dedicated credentials
are required. Never rewrite the homologation marker to enable commercial use.
"""
import re


def verify_commercial_configuration(env, client):
    if env.get("IVEPLAY_COMMERCIAL_MAC_ENABLED") != "yes":
        raise RuntimeError("Commercial MAC disabled")
    if env.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Emulator cannot serve commercial MAC")
    project = env.get("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT")
    database = env.get("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE")
    if (not isinstance(project, str) or not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project)
            or project.startswith("demo-")
            or not isinstance(database, str)
            or not re.fullmatch(r"[a-z][a-z0-9-]{2,61}[a-z0-9]", database)):
        raise RuntimeError("Explicit named commercial database required")
    if (client.project != project
            or getattr(client, "_database_string", None) != f"projects/{project}/databases/{database}"):
        raise RuntimeError("Commercial database mismatch")
    if env.get("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT") != "production":
        raise RuntimeError("Commercial provider configuration required")
    marker = client.collection("system").document("commercial_guard").get(timeout=10,retry=None).to_dict()
    if marker != {"purpose":"iveplay-commercial", "project":project,
                  "database":database, "synthetic_data_only":False}:
        raise RuntimeError("Commercial database guard missing or invalid")
    synthetic = client.collection("system").document("homologation_guard").get(timeout=10,retry=None)
    if synthetic.exists:
        raise RuntimeError("Homologation database cannot serve commercial MAC")
    return project, database
