"""Read-only founder PRO installation preflight. No Firestore writes."""
import argparse
import re
from google.cloud import firestore
from firestore_devices import digest

def inspect(client, installation_id, mac):
    row = client.collection("installations").document(installation_id).get().to_dict()
    if not row:
        return {"found": False, "ready": False, "checks": {"installation_exists": False}}
    key_hash = row.get("key_hash")
    valid_key = isinstance(key_hash, str) and bool(re.fullmatch(r"[0-9a-f]{64}", key_hash))
    mac_index = client.collection("device_macs").document(digest("pro:" + mac)).get().to_dict()
    key_index = (client.collection("device_keys").document(digest("pro:" + key_hash)).get().to_dict()
                 if valid_key else None)
    checks = {
        "installation_exists": True,
        "app_is_pro": row.get("app") == "pro",
        "mac_matches": row.get("mac") == mac,
        "document_id_matches": row.get("id") == installation_id,
        "not_blocked": row.get("blocked") is False,
        "not_retired": not bool(row.get("retired")),
        "not_archived": not bool(row.get("archived_at")),
        "no_recovery_pending": not bool(row.get("recovery_pending")),
        "key_hash_format_valid": valid_key,
        "mac_index_matches": mac_index == {"id": installation_id},
        "key_index_matches": key_index == {"id": installation_id},
        "no_other_owner": row.get("owner_id") is None,
        "not_paid": row.get("license_kind") != "paid",
        "no_existing_founder_grant": not (isinstance(row.get("founder_grant"), dict)
            and row["founder_grant"].get("authorized") is True
            and row["founder_grant"].get("revoked_at") is None),
    }
    return {"found": True, "ready": all(checks.values()), "checks": checks}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--installation-id", required=True)
    parser.add_argument("--mac", required=True)
    args = parser.parse_args()
    if args.project != "iveplay" and not args.project.startswith("demo-"):
        parser.error("Project not permitted")
    if not re.fullmatch(r"[0-9a-f]{32}", args.installation_id):
        parser.error("Invalid installation ID")
    if not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", args.mac):
        parser.error("Invalid MAC")
    client = firestore.Client(project=args.project)
    try:
        result = inspect(client, args.installation_id, args.mac)
        for name, passed in result["checks"].items():
            print(f"{name}: {'OK' if passed else 'REVIEW'}")
        print("READ_ONLY_PREFLIGHT:", "PASS" if result["ready"] else "REVIEW")
    finally:
        client.close()

if __name__ == "__main__":
    main()
