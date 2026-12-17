"""Read-only PREMIUM pilot audit. No enrollment, payments, or credential output."""
import os
import re
from google.cloud import firestore
from firestore_auth import ref
from firestore_devices import digest
from commercial_pilot_identity import _open_source, _read_verified_identity, PilotIdentityError
from mac_commercial_client import create_commercial_client
from mac_commercial_preflight import verify_commercial_configuration


def audit(source, destination, mac, *, env=None):
    env = os.environ if env is None else env
    if (env.get("IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED") != "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", mac)
            or source.project != "iveplay"
            or getattr(source, "_database_string", None) != "projects/iveplay/databases/(default)"):
        raise PilotIdentityError("Audit unavailable")
    if verify_commercial_configuration(env, destination) != ("iveplay-fbbac", "(default)"):
        raise PilotIdentityError("Unexpected commercial database")

    @firestore.transactional
    def find_source(tx):
        marker = ref(source, "system", "homologation_guard").get(transaction=tx).to_dict()
        if (marker != {"purpose":"iveplay-homologation", "project":"iveplay",
                       "database":"(default)", "synthetic_data_only":True}
                or ref(source, "system", "commercial_guard").get(transaction=tx).exists):
            raise PilotIdentityError("Invalid source boundary")
        index = ref(source, "device_macs", digest("premium:"+mac)).get(transaction=tx).to_dict()
        return index
    index = find_source(source.transaction(read_only=True))
    if index is None:
        return "private_mac_index_missing"
    ident = index.get("id")
    if not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident):
        return "private_mac_index_invalid"
    configured = env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
    if configured and configured != ident:
        return "private_installation_conflict"
    checked_env = dict(env, IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID=ident)
    _, _, hashed = _read_verified_identity(source, mac, env=checked_env, app="premium")

    @firestore.transactional
    def inspect_destination(tx):
        marker = ref(destination, "system", "commercial_guard").get(transaction=tx).to_dict()
        if (marker != {"purpose":"iveplay-commercial", "project":"iveplay-fbbac",
                       "database":"(default)", "synthetic_data_only":False}
                or ref(destination, "system", "homologation_guard").get(transaction=tx).exists):
            raise PilotIdentityError("Invalid destination boundary")
        row = ref(destination, "installations", ident).get(transaction=tx).to_dict()
        key_index = ref(destination, "device_keys", digest("premium:"+hashed)).get(transaction=tx).to_dict()
        mac_index = ref(destination, "device_macs", digest("premium:"+mac)).get(transaction=tx).to_dict()
        customer = ref(destination, "commercial_mac_customers", ident).get(transaction=tx).to_dict()
        if all(x is None for x in (row, key_index, mac_index, customer)):
            return "commercial_records_absent"
        if (not isinstance(row, dict) or row.get("id") != ident
                or row.get("app") != "premium" or row.get("mac") != mac
                or row.get("key_hash") != hashed
                or key_index != {"id":ident} or mac_index != {"id":ident}):
            return "commercial_identity_conflict"
        if (not isinstance(customer, dict) or customer.get("installation_id") != ident
                or customer.get("seller_id") != row.get("owner_id")
                or customer.get("environment") != "production"
                or not isinstance(customer.get("customer_id"), str)
                or not customer["customer_id"].startswith("cus_")):
            return "commercial_customer_link_requires_review"
        if row.get("blocked") is not False or any(row.get(k) for k in ("retired", "archived_at", "recovery_pending")):
            return "commercial_device_restricted"
        return "commercial_identity_matches"
    result = inspect_destination(destination.transaction(read_only=True))
    if (ident, mac, hashed) != _read_verified_identity(source, mac, env=checked_env, app="premium"):
        return "private_identity_changed"
    return result


def main():
    mac = input("MAC atual do IVEPLAY PREMIUM: ").strip().upper()
    if not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", mac):
        raise PilotIdentityError("Invalid MAC")
    source = _open_source()
    try:
        destination = create_commercial_client()
        try:
            print(audit(source, destination, mac))
        finally:
            destination.close()
    finally:
        source.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Audit refused (" + type(exc).__name__ + ")")
        raise SystemExit(1) from None
