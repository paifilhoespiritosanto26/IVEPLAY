"""Read-only assessment of a single already-authorized PRO pilot identity.

No device key disclosure, no copying of licenses, no enrollment or writes.
A future commercial admission must separately validate the seller and customer.
"""
import os
import re
import getpass
import warnings
from google.cloud import firestore
from firestore_auth import ref
from firestore_devices import digest


class PilotIdentityError(RuntimeError):
    pass


def _read_verified_identity(client, mac, *, env=None, app="pro"):
    env = os.environ if env is None else env
    if app not in ("pro", "premium"):
        raise PilotIdentityError("Unsupported pilot application")
    ident = env.get("IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID", "") if app == "pro" else env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID", "")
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
        if (row.get("id") != ident or row.get("app") != app or row.get("mac") != mac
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
        for collection, key in (("device_keys",digest(app+":"+hashed)),
                                ("device_macs",digest(app+":"+mac))):
            if ref(client,collection,key).get(transaction=tx).to_dict() != {"id":ident}:
                raise PilotIdentityError("Pilot identity index mismatch")
        # Internal only: copy no entitlement, owner, trial or payment data.
        return (ident,mac,hashed)
    return read(client.transaction())


def assess_identity(client, mac, *, env=None, app="pro"):
    _read_verified_identity(client,mac,env=env,app=app)
    return {"status":"identity_verified","app":app,
            "mac_preservation_possible":True,"license_transfer":False}


def _open_source():
    """Open only the existing homologation client."""
    if os.environ.get("IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED")!="yes":
        raise PilotIdentityError("Pilot assessment disabled")
    from firestore_homologation_preflight import verify_environment
    from google.oauth2 import service_account
    if verify_environment()!=("iveplay","(default)"):
        raise PilotIdentityError("Unexpected homologation database")
    credentials=service_account.Credentials.from_service_account_file(
        "/etc/secrets/firebase-service-account.json")
    if (credentials.project_id!="iveplay"
            or credentials.service_account_email!="iveplay-render@iveplay.iam.gserviceaccount.com"):
        raise PilotIdentityError("Unexpected homologation credential")
    return firestore.Client(project="iveplay",database="(default)",credentials=credentials)


def main():
    if os.environ.get("IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED")!="yes":
        raise PilotIdentityError("Pilot assessment disabled")
    mac=input("MAC atual do IVEPLAY PRO: ").strip().upper()
    if not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",mac):
        raise PilotIdentityError("Invalid MAC")
    client=_open_source()
    try:
        result=assess_identity(client,mac)
        print(result["status"])
    finally:
        client.close()


def admission_main():
    """Explicit operator action only; never create a charge or grant a license."""
    from commercial_device_enrollment import operator_guard,admit_verified_pilot
    from mac_commercial_client import create_commercial_client
    operator_guard()
    if any(os.environ.get(k)!="yes" for k in (
            "IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED",
            "IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED")):
        raise PilotIdentityError("Pilot admission disabled")
    username=input("Usuario comercial do fundador: ").strip()
    mac=input("MAC atual do IVEPLAY PRO: ").strip().upper()
    if not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",mac):
        raise PilotIdentityError("Invalid MAC")
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        customer=getpass.getpass("ID do cliente Asaas de producao: ")
        tax=getpass.getpass("CPF/CNPJ autorizado do cliente: ")
    if input("Digite VINCULAR PRO SEM LICENCA para confirmar: ")!="VINCULAR PRO SEM LICENCA":
        print("Cancelado")
        return
    source=_open_source()
    try:
        dest=create_commercial_client()
        try:
            result=admit_verified_pilot(source,dest,mac,username,customer,expected_tax_id=tax)
            if result!={"status":"admitted","app":"pro","active":False}:
                raise PilotIdentityError("Unexpected admission result")
            print("admitted_inactive")
        finally:
            dest.close()
    finally:
        source.close()


def premium_admission_main():
    """Explicit operator-only PREMIUM pilot; no charge, license grant or MAC rotation."""
    from commercial_device_enrollment import operator_guard, admit_verified_pilot
    from mac_commercial_client import create_commercial_client
    operator_guard()
    if any(os.environ.get(k) != "yes" for k in (
            "IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED",
            "IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED",
            "IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED")):
        raise PilotIdentityError("Premium admission disabled")
    username = input("Usuario comercial do fundador: ").strip()
    mac = input("MAC atual do IVEPLAY PREMIUM: ").strip().upper()
    if not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", mac):
        raise PilotIdentityError("Invalid MAC")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        customer = getpass.getpass("ID do cliente Asaas de producao: ")
        tax = getpass.getpass("CPF/CNPJ autorizado do cliente: ")
    if input("Digite VINCULAR PREMIUM SEM LICENCA para confirmar: ") != "VINCULAR PREMIUM SEM LICENCA":
        print("Cancelado")
        return
    source = _open_source()
    try:
        dest = create_commercial_client()
        try:
            result = admit_verified_pilot(source, dest, mac, username, customer,
                                          expected_tax_id=tax, app="premium")
            if result != {"status":"admitted", "app":"premium", "active":False}:
                raise PilotIdentityError("Unexpected admission result")
            print("admitted_inactive")
        finally:
            dest.close()
    finally:
        source.close()


if __name__=="__main__":
    try:
        import sys
        if sys.argv[1:]==["--admit-premium"]:
            premium_admission_main()
        elif sys.argv[1:]==["--admit"]:
            admission_main()
        elif not sys.argv[1:]:
            main()
        else:
            raise PilotIdentityError("Unknown command")
    except Exception as exc:
        print("Verificacao recusada ("+type(exc).__name__+")")
        raise SystemExit(1) from None
