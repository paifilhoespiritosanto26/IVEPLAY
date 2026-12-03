"""Read-only Firestore homologation preflight. Never enables device routes."""
import os
import re
from google.cloud import firestore

def verify_environment():
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Real homologation must not use an emulator")
    project = os.environ.get("IVEPLAY_HOMOLOGATION_PROJECT", "")
    database = os.environ.get("IVEPLAY_HOMOLOGATION_DATABASE", "")
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project) or project.startswith("demo-"):
        raise RuntimeError("Explicit real homologation project required")
    if database != "(default)" and not re.fullmatch(r"[a-z][a-z0-9-]{2,61}[a-z0-9]", database):
        raise RuntimeError("Explicit homologation database required")
    if os.environ.get("IVEPLAY_HOMOLOGATION_CONFIRMED") != "yes":
        raise RuntimeError("Administrator must confirm isolated test project and billing disabled")
    return project, database

def verify_database(client, project, database):
    if client.project != project:
        raise RuntimeError("Project mismatch")
    marker = client.collection("system").document("homologation_guard").get(timeout=10).to_dict()
    if marker != {"purpose":"iveplay-homologation","project":project,"database":database,"synthetic_data_only":True}:
        raise RuntimeError("Homologation marker missing or invalid")

def main():
    project, database = verify_environment()
    client = firestore.Client(project=project, database=database)
    try:
        verify_database(client, project, database)
        print("Homologation marker verified; activation remains disabled")
    finally:
        client.close()

if __name__ == "__main__":
    main()
