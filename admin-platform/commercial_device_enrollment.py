"""Operator-only commercial device admission; no public route or trial grant.
An explicit seller and independently verified production Asaas customer are required.
Never copy a synthetic entitlement or accept a client-asserted founder license.
"""
import os
import re
import secrets
import uuid
import time
from google.cloud import firestore
from firestore_auth import ref,account_chain
from firestore_devices import APPS,validate_key,digest
from mac_commercial_preflight import verify_commercial_configuration

class EnrollmentError(RuntimeError):
    pass

def plan_device(app,key,seller,customer,ident,mac,now):
    validate_key(key)
    if (app not in APPS or not isinstance(seller,str)
            or not re.fullmatch(r"[a-f0-9]{32}",seller)
            or not isinstance(customer,str) or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer)
            or customer.startswith("cus_fixture_")
            or not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident)
            or not isinstance(mac,str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",mac)
            or type(now) is not int or now<=0):
        raise EnrollmentError("Invalid device enrollment")
    key_hash=digest(key)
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
