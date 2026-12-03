"""Explicit one-shot synthetic write check, not a web route or startup action."""
import os
import uuid
from google.cloud import firestore
from firestore_homologation_preflight import verify_environment, verify_database

def check_write(client):
    project, database = verify_environment()
    if os.environ.get("IVEPLAY_HOMOLOGATION_WRITE_TEST") != "yes":
        raise RuntimeError("Explicit write test authorization required")
    verify_database(client, project, database)
    ident = uuid.uuid4().hex
    doc = client.collection("homologation_probes").document(ident)
    payload = {"purpose":"synthetic-write-check","nonce":ident}
    created = False
    try:
        doc.create(payload, timeout=10, retry=None)
        created = True
        snapshot = doc.get(timeout=10, retry=None)
        if snapshot.to_dict() != payload:
            raise RuntimeError("Synthetic readback mismatch")
    finally:
        if created:
            doc.delete(timeout=10, retry=None)
    if doc.get(timeout=10, retry=None).exists:
        raise RuntimeError("Synthetic cleanup not verified")
    return True

def main():
    project, database = verify_environment()
    if os.environ.get("IVEPLAY_HOMOLOGATION_WRITE_TEST") != "yes":
        raise RuntimeError("Explicit write test authorization required")
    client = firestore.Client(project=project, database=database)
    try:
        check_write(client)
        print("Synthetic write, read and cleanup verified")
    finally:
        client.close()

if __name__ == "__main__":
    main()
