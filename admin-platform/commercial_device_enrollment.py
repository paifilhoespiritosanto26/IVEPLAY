"""Operator-only commercial device admission; no public route or trial grant.
An explicit seller and independently verified production Asaas customer are required.
Never copy a synthetic entitlement or accept a client-asserted founder license.
"""
import os
import re
import secrets
import uuid
import time
import getpass
import warnings
from google.cloud import firestore
from firestore_auth import ref,account_chain,username_key
from firestore_devices import APPS,validate_key,digest
from mac_commercial_preflight import verify_commercial_configuration

class EnrollmentError(RuntimeError):
    pass

def plan_device(app,key,seller,customer,ident,mac,now):
    validate_key(key)
    return _plan_identity(app,digest(key),seller,customer,ident,mac,now)


def _plan_identity(app,key_hash,seller,customer,ident,mac,now):
    if (not isinstance(key_hash,str) or not re.fullmatch(r"[a-f0-9]{64}",key_hash)
            or app not in APPS or not isinstance(seller,str)
            or not re.fullmatch(r"[a-f0-9]{32}",seller)
            or not isinstance(customer,str) or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer)
            or customer.startswith("cus_fixture_")
            or not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident)
            or not isinstance(mac,str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",mac)
            or type(now) is not int or now<=0):
        raise EnrollmentError("Invalid device enrollment")
    return [
        ("installations",ident,dict(id=ident,app=app,mac=mac,key_hash=key_hash,owner_id=seller,
            created_at=now,trial_started_at=None,expires_at=None,blocked=False,
            trial_restricted=True,license_kind="unknown",source="commercial_enrollment_v1")),
        ("device_keys",digest(app+":"+key_hash),{"id":ident}),
        ("device_macs",digest(app+":"+mac),{"id":ident}),
        ("commercial_mac_customers",ident,{"installation_id":ident,"seller_id":seller,
            "customer_id":customer,"environment":"production"}),
    ]

def create_records(client,tx,records,project,database,now):
    marker=ref(client,"system","commercial_guard").get(transaction=tx).to_dict()
    if (marker!={"purpose":"iveplay-commercial","project":project,"database":database,"synthetic_data_only":False}
            or ref(client,"system","homologation_guard").get(transaction=tx).exists):
        raise EnrollmentError("Invalid commercial guard")
    device=records[0][2]
    seller=device["owner_id"]
    chain=account_chain(client,tx,seller,now)
    if any(row.get("source") not in ("commercial_bootstrap_v1","commercial_account_v1") for row in chain.values()):
        raise EnrollmentError("Commercial seller unavailable")
    wallet=ref(client,"commercial_wallets",seller).get(transaction=tx).to_dict() or {}
    credits=ref(client,"credit_wallets",seller).get(transaction=tx).to_dict() or {}
    if (wallet.get("seller_id")!=seller or wallet.get("environment")!="production"
            or wallet.get("currency")!="BRL" or credits.get("account_id")!=seller
            or any(type(wallet.get(k)) is not int or wallet[k]<0 for k in ("available_cents","reserved_cents","revision"))
            or type(credits.get("balance")) is not int or credits["balance"]<0):
        raise EnrollmentError("Seller wallets unavailable")
    docs=[(ref(client,col,key),row) for col,key,row in records]
    if any(doc.get(transaction=tx).exists for doc,row in docs):
        raise EnrollmentError("Existing enrollment; manual review required")
    for doc,row in docs:
        tx.create(doc,row)

def enroll_device(client,app,key,seller,customer_id,*,expected_tax_id):
    """Operator-only seam: caller must establish seller authorization and consent.
    Independently retrieve and match the customer before database writes.
    """
    if os.environ.get("IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED")!="yes":
        raise EnrollmentError("Enrollment disabled")
    project,database=verify_commercial_configuration(os.environ,client)
    if project!="iveplay-fbbac" or database!="(default)":
        raise EnrollmentError("Unexpected commercial database")
    from commercial_customer_verification import verify_customer
    verified_customer=verify_customer(customer_id,expected_tax_id)
    now=int(time.time())
    ident=uuid.uuid4().hex
    mac="02:"+":".join(f"{b:02X}" for b in secrets.token_bytes(5))
    records=plan_device(app,key,seller,verified_customer,ident,mac,now)
    @firestore.transactional
    def apply(tx):
        if os.environ.get("IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED")!="yes":
            raise EnrollmentError("Enrollment disabled")
        create_records(client,tx,records,project,database,now)
    apply(client.transaction())
    return {"id":ident,"mac":mac,"app":app,"active":False}


def resolve_founder(client, username):
    """Resolve the actual root, not a caller-supplied account ID."""
    project,database=verify_commercial_configuration(os.environ,client)
    if (project,database)!=("iveplay-fbbac","(default)"):
        raise EnrollmentError("Unexpected commercial database")
    @firestore.transactional
    def read(tx):
        marker=ref(client,"system","commercial_guard").get(transaction=tx).to_dict()
        if (marker!={"purpose":"iveplay-commercial","project":project,
                    "database":database,"synthetic_data_only":False}
                or ref(client,"system","homologation_guard").get(transaction=tx).exists):
            raise EnrollmentError("Invalid commercial guard")
        root=ref(client,"system","super_admin").get(transaction=tx).to_dict() or {}
        index=ref(client,"usernames",username_key(username)).get(transaction=tx).to_dict() or {}
        ident=root.get("account_id")
        if (not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident)
                or index.get("account_id")!=ident):
            raise EnrollmentError("Commercial founder unavailable")
        chain=account_chain(client,tx,ident,int(time.time()))
        row=chain.get(ident,{})
        if (len(chain)!=1 or row.get("id")!=ident or row.get("role")!="super_admin"
                or row.get("source")!="commercial_bootstrap_v1"
                or row.get("parent_id") is not None):
            raise EnrollmentError("Commercial founder unavailable")
        return ident
    return read(client.transaction())


def operator_guard():
    if (os.environ.get("IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED")!="yes"
            or any(os.environ.get(k)=="yes" for k in (
                "IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED",
                "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED",
                "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED"))):
        raise EnrollmentError("Isolated enrollment required")


def main():
    """Interactive Render Shell only. Use actual device credentials with consent."""
    operator_guard()
    username=input("Usuario comercial do fundador: ").strip()
    app=input("Aplicativo (original/pro/premium/ultra_hd): ").strip().lower()
    if app not in APPS:
        raise EnrollmentError("Invalid app")
    # Refuse getpass fallback instead of echoing secrets on an unsupported shell.
    with warnings.catch_warnings():
        warnings.simplefilter("error",getpass.GetPassWarning)
        key=getpass.getpass("Chave real da instalacao (64 caracteres hex): ")
        validate_key(key)
        customer=getpass.getpass("ID do cliente Asaas de producao: ")
        tax=getpass.getpass("CPF/CNPJ autorizado do cliente: ")
    if input("Digite VINCULAR DISPOSITIVO para confirmar: ")!="VINCULAR DISPOSITIVO":
        print("Cancelado")
        return
    from mac_commercial_client import create_commercial_client
    client=create_commercial_client()
    try:
        seller=resolve_founder(client,username)
        operator_guard()
        result=enroll_device(client,app,key,seller,customer,expected_tax_id=tax)
        print("Dispositivo vinculado; licenca inativa; MAC:",result["mac"])
    finally:
        client.close()


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("Vinculacao recusada ("+type(exc).__name__+")")
        raise SystemExit(1) from None


def admit_verified_pilot(source,client,mac,username,customer_id,*,expected_tax_id,app="pro"):
    """One authorized pilot only; no public endpoint or source writes.

    The source and destination are separate databases, not a distributed
    transaction. Recheck the source immediately before destination creation.
    Existing destination records always require manual review.
    """
    operator_guard()
    if app not in ("pro", "premium"):
        raise EnrollmentError("Unsupported pilot application")
    if app == "premium" and os.environ.get("IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED")!="yes":
        raise EnrollmentError("Premium pilot admission disabled")
    if os.environ.get("IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED")!="yes":
        raise EnrollmentError("Pilot admission disabled")
    from commercial_pilot_identity import _read_verified_identity
    from commercial_customer_verification import verify_customer
    project,database=verify_commercial_configuration(os.environ,client)
    if (project,database)!=("iveplay-fbbac","(default)"):
        raise EnrollmentError("Unexpected commercial database")
    seller=resolve_founder(client,username)
    first=_read_verified_identity(source,mac,app=app)
    customer=verify_customer(customer_id,expected_tax_id)
    if first!=_read_verified_identity(source,mac,app=app):
        raise EnrollmentError("Pilot identity changed")
    ident,verified_mac,hashed=first
    now=int(time.time())
    records=_plan_identity(app,hashed,seller,customer,ident,verified_mac,now)
    @firestore.transactional
    def apply(tx):
        operator_guard()
        if app == "premium" and os.environ.get("IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED")!="yes":
            raise EnrollmentError("Premium pilot admission disabled")
        if os.environ.get("IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED")!="yes":
            raise EnrollmentError("Pilot admission disabled")
        if (ref(client,"system","super_admin").get(transaction=tx).to_dict()!={"account_id":seller}
                or ref(client,"usernames",username_key(username)).get(transaction=tx).to_dict()!={"account_id":seller}):
            raise EnrollmentError("Founder identity changed")
        create_records(client,tx,records,project,database,now)
    apply(client.transaction())
    return {"status":"admitted","app":app,"active":False}
