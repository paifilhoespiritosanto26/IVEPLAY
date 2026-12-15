"""Read-only assessment of a single already-authorized PRO pilot identity.

No device key disclosure, no copying of licenses, no enrollment or writes.
A future commercial admission must separately validate the seller and customer.
"""
import os
import re
from google.cloud import firestore
from firestore_auth import ref
from firestore_devices import digest


class PilotIdentityError(RuntimeError):
    pass


def assess_identity(client, mac, *, env=None):
    env = os.environ if env is None else env
    ident = env.get("IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID", "")
    if (env.get("IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED") != "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or client.project != "iveplay"
            or getattr(client, "_database_string", None) != "projects/iveplay/databases/(default)"
            or not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident)
            or not isinstance(mac, str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", mac)):
        raise PilotIdentityError("Pilot assessment unavailable")

    @firestore.transactional
    def read(tx):
        marker = ref(client,"system","homologation_guard").get(transaction=tx).to_dict()
        if (marker != {"purpose":"iveplay-homologation","project":"iveplay",
                       "database":"(default)","synthetic_data_only":True}
                or ref(client,"system","commercial_guard").get(transaction=tx).exists):
            raise PilotIdentityError("Invalid source boundary")
        row = ref(client,"installations",ident).get(transaction=tx).to_dict() or {}
        hashed = row.get("key_hash")
        if (row.get("id") != ident or row.get("app") != "pro" or row.get("mac") != mac
                or row.get("blocked") is not False
                or any(row.get(k) for k in ("retired","archived_at","recovery_pending"))
                or not isinstance(hashed,str) or not re.fullmatch(r"[a-f0-9]{64}",hashed)):
            raise PilotIdentityError("Pilot identity unavailable")
        root = ref(client,"system","super_admin").get(transaction=tx).to_dict() or {}
        owner = row.get("owner_id")
        if (not isinstance(owner,str) or not re.fullmatch(r"[a-f0-9]{32}",owner)
                or root.get("account_id") != owner):
            raise PilotIdentityError("Pilot ownership requires review")
        account = ref(client,"accounts",owner).get(transaction=tx).to_dict() or {}
        if (account.get("role")!="super_admin" or account.get("status")!="active"
                or account.get("parent_id") is not None
                or account.get("source")=="hosted_panel_sandbox_login"):
            raise PilotIdentityError("Pilot ownership requires review")
        for collection, key in (("device_keys",digest("pro:"+hashed)),
                                ("device_macs",digest("pro:"+mac))):
            if ref(client,collection,key).get(transaction=tx).to_dict() != {"id":ident}:
                raise PilotIdentityError("Pilot identity index mismatch")
        # Do not return identifiers, hashes, customer data or license fields.
        return {"status":"identity_verified","app":"pro",
                "mac_preservation_possible":True,"license_transfer":False}
    return read(client.transaction())
