"""Explicit one-shot runner for subscription notices; no automatic schedule here."""
import logging
import os
import time

def main():
    if os.environ.get("IVEPLAY_SUBSCRIPTION_REMINDERS_ENABLED") != "yes":
        raise RuntimeError("Subscription reminders disabled")
    import panel_registry as registry
    if (not registry.customer_service() and os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") != "yes") or os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Unexpected environment")
    from firestore_homologation_preflight import verify_environment
    from google.oauth2 import service_account
    from google.cloud import firestore
    from firestore_private_preflight import verify_private_database
    from subscription_expiry_notices import scan_due_reminders
    if (registry.environment() if registry.customer_service() else verify_environment()) != ("iveplay", "(default)"):
        raise RuntimeError("Unexpected database")
    cred = service_account.Credentials.from_service_account_file("/etc/secrets/firebase-service-account.json")
    if cred.project_id != "iveplay" or cred.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com":
        raise RuntimeError("Unexpected credential")
    client = firestore.Client(project="iveplay", database="(default)", credentials=cred)
    try:
        # Internal panel notices do not use the single-device pilot.
        verify_private_database(client, panel_only=True)
        from subscription_reminder_daily_lock import claim_daily_run, renew_lease, finish_daily_run
        now = int(time.time())
        claim = claim_daily_run(client, now=now)
        if claim is None:
            print("subscription_reminders skipped: outside window, busy or already complete", flush=True)
            return False
        try:
            cursor = None
            scanned = created = failed = 0
            while True:
                if not renew_lease(client, claim):
                    raise RuntimeError("Reminder lease lost")
                page = scan_due_reminders(client, now=now, limit=25, after=cursor)
                scanned += page["scanned"]
                created += page["created"]
                failed += page["failed"]
                cursor = page["next_cursor"]
                if cursor is None:
                    break
            print(f"subscription_reminders scanned={scanned} created={created} failed={failed}", flush=True)
            if failed:
                raise RuntimeError("Subscription reminder scan incomplete")
            if not finish_daily_run(client, claim, True):
                raise RuntimeError("Reminder completion lease lost")
            return True
        except Exception:
            try:
                finish_daily_run(client, claim, False)
            except Exception as exc:
                logging.warning("subscription_reminder_release_failed type=%s", type(exc).__name__)
            raise
    finally:
        client.close()

if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        logging.error("subscription_reminders_failed type=%s", type(exc).__name__)
        raise SystemExit(1)
