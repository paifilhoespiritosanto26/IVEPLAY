"""Read-only PRO hosting readiness report. Never prints secrets or contacts Firebase."""
import json
import os
from pathlib import Path

REQUIRED = {
    "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
    "IVEPLAY_PRIVATE_PILOT_ENABLED": "yes",
    "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
    "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
    "IVEPLAY_HOMOLOGATION_PROJECT": "iveplay",
    "IVEPLAY_HOMOLOGATION_DATABASE": "(default)",
    "IVEPLAY_HOMOLOGATION_CONFIRMED": "yes",
    "IVEPLAY_HOMOLOGATION_WRITE_TEST": "no",
}
FORBIDDEN = ("FIRESTORE_EMULATOR_HOST", "IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID",
             "IVEPLAY_PRIVATE_SCOPED_TRIAL_MAC", "IVEPLAY_PRIVATE_ORIGINAL_TRIAL_MAC")
SECRET_FILE = "/etc/secrets/firebase-service-account.json"

def check(env=None, secret_path=SECRET_FILE):
    env = os.environ if env is None else env
    flags = {key: ("ok" if env.get(key) == value else "missing_or_invalid")
             for key, value in REQUIRED.items()}
    forbidden = {key: ("ok" if not env.get(key) else "forbidden")
                 for key in FORBIDDEN}
    key_hash = "present" if env.get("IVEPLAY_PRIVATE_PRO_KEY_HASH") else "missing"
    secret = "present" if Path(secret_path).is_file() else "missing"
    ready = (all(v == "ok" for v in flags.values())
             and all(v == "ok" for v in forbidden.values())
             and key_hash == "present" and secret == "present")
    return {"ready_for_live_firebase_preflight": ready, "flags": flags,
            "forbidden": forbidden, "enrollment_key_hash": key_hash,
            "service_account_file": secret,
            "note": "Does not verify credentials, Firestore data or payment readiness"}

if __name__ == "__main__":
    report = check()
    print(json.dumps(report, indent=2, sort_keys=True))
    raise SystemExit(0 if report["ready_for_live_firebase_preflight"] else 1)
