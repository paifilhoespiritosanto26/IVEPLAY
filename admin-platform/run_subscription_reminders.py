"""Explicit one-shot runner for subscription notices; no automatic schedule here."""
import logging
import os
import time

def main():
    if os.environ.get("IVEPLAY_SUBSCRIPTION_REMINDERS_ENABLED") != "yes":
        raise RuntimeError("Subscription reminders disabled")
    if os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes" or os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Unexpected environment")
    from firestore_homologation_preflight import verify_environment
    from google.oauth2 import service_account
    from google.cloud import firestore
    from firestore_private_preflight import verify_private_database
    from subscription_expiry_notices import scan_due_reminders
    if verify_environment() != ("iveplay", "(default)"):
        raise RuntimeError("Unexpected database")
    cred = service_account.Credentials.from_service_account_file("/etc/secrets/firebase-service-account.json")
    if cred.project_id != "iveplay" or cred.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
        raise RuntimeError("Unexpected credential")
    client = firestore.Client(project="iveplay", database="(default)", credentials=cred)
    try:
        verify_private_database(client)
        now = int(time.time())
        cursor = None
        scanned = created = failed = 0
        while True:
            page = scan_due_reminders(client, now=now, limit=100, after=cursor)
            scanned += page["scanned"]
            created += page["created"]
            failed += page["failed"]
            cursor = page["next_cursor"]
            if cursor is None:
                break
        print(f"subscription_reminders scanned={scanned} created={created} failed={failed}", flush=True)
        if failed:
            raise RuntimeError("Subscription reminder scan incomplete")
    finally:
        client.close()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logging.error("subscription_reminders_failed type=%s", type(exc).__name__)
        raise SystemExit(1)
