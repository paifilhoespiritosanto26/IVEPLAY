"""Operator-only founder license grant/revoke. Never exposes an HTTP endpoint.

Requires an authenticated founder session, explicit MAC and installation ID,
and an interactive confirmation. Defaults to dry-run.
"""
import argparse
import getpass
import os
import re

from google.cloud import firestore
from firestore_devices import set_founder_permanent_license


def main():
    parser = argparse.ArgumentParser(description="Founder PRO license operator command")
    parser.add_argument("--project", required=True)
    parser.add_argument("--installation-id", required=True)
    parser.add_argument("--mac", required=True)
    parser.add_argument("--revoke", action="store_true")
    parser.add_argument("--execute", action="store_true", help="Actually write to Firestore")
    args = parser.parse_args()
    if args.project != "iveplay" and not args.project.startswith("demo-"):
        parser.error("Project not permitted")
    if not re.fullmatch(r"[0-9a-f]{32}", args.installation_id):
        parser.error("Invalid installation ID")
    if not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", args.mac):
        parser.error("Invalid MAC")
    if os.environ.get("FIRESTORE_EMULATOR_HOST") and args.project == "iveplay":
        parser.error("Cannot use real project with emulator host")
    operation = "REVOKE" if args.revoke else "GRANT"
    print("Project:", args.project, "Installation:", args.installation_id,
          "MAC:", args.mac, "Operation:", operation)
    if not args.execute:
        print("DRY RUN ONLY: no Firestore write performed")
        return
    if os.environ.get("IVEPLAY_FOUNDER_OPERATOR_ENABLED") != "yes":
        parser.error("Operator execution disabled; explicit environment opt-in required")
    phrase = f"{operation} {args.installation_id} {args.mac}"
    if input("Type exactly '" + phrase + "' to continue: ") != phrase:
        parser.error("Confirmation mismatch")
    token = getpass.getpass("Founder session token (hidden): ")
    client = firestore.Client(project=args.project)
    try:
        # The operation independently revalidates session, role and installation.
        result = set_founder_permanent_license(
            client, token, args.installation_id, args.mac, revoke=args.revoke
        )
        print("Operation completed:", result["ok"], "Revoked:", result["revoked"])
    finally:
        client.close()


if __name__ == "__main__":
    main()
