"""One-time operator-only bootstrap of an empty commercial founder account.
No HTTP endpoint, startup hook, Sandbox copy, or provider call.
"""
import os
import re
import time
import uuid
import getpass
from google.cloud import firestore
from werkzeug.security import generate_password_hash
from firestore_auth import ref, username_key, require_password
from mac_commercial_client import create_commercial_client
from mac_commercial_preflight import verify_commercial_configuration

class BootstrapError(RuntimeError):
    pass

MUTATION_FLAGS=("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED",
                "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED",
                "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED")

def guard(env):
    if (env.get("IVEPLAY_COMMERCIAL_BOOTSTRAP_ENABLED")!="yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or any(env.get(k)=="yes" for k in MUTATION_FLAGS)
            or env.get("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT")!="iveplay-fbbac"
            or env.get("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE")!="(default)"):
        raise BootstrapError("Bootstrap disabled")

def plan_founder(username,password,ident,now):
    key=username_key(username)
    require_password(password,16)
    if not isinstance(ident,str) or not re.fullmatch(r"[a-f0-9]{32}",ident) or type(now) is not int or now<=0:
        raise BootstrapError("Invalid founder identity")
    return (
        ("accounts",ident,{"id":ident,"parent_id":None,"username":username,
            "password_hash":generate_password_hash(password),"role":"super_admin",
            "status":"active","expires_at":None,"created_at":now,"source":"commercial_bootstrap_v1"}),
        ("usernames",key,{"account_id":ident}),
        ("system","super_admin",{"account_id":ident}),
        ("commercial_wallets",ident,{"seller_id":ident,"environment":"production","currency":"BRL",
            "available_cents":0,"reserved_cents":0,"revision":0}),
        ("credit_wallets",ident,{"account_id":ident,"balance":0,"unlimited_until":None}),
    )

def create_records(client,tx,records,project,database):
    expected={"purpose":"iveplay-commercial","project":project,"database":database,
              "synthetic_data_only":False}
    if (ref(client,"system","commercial_guard").get(transaction=tx).to_dict()!=expected
            or ref(client,"system","homologation_guard").get(transaction=tx).exists):
        raise BootstrapError("Invalid commercial guard")
    # Do not add a root to a nonempty account database.
    if list(client.collection("accounts").limit(1).stream(transaction=tx)):
        raise BootstrapError("Existing account requires manual review")
    docs=[(ref(client,col,key),row) for col,key,row in records]
    if any(doc.get(transaction=tx).exists for doc,_ in docs):
        raise BootstrapError("Existing bootstrap record")
    for doc,row in docs:
        tx.create(doc,row)

def bootstrap_founder(client,username,password):
    guard(os.environ)
    project,database=verify_commercial_configuration(os.environ,client)
    records=plan_founder(username,password,uuid.uuid4().hex,int(time.time()))
    @firestore.transactional
    def apply(tx):
        guard(os.environ)
        create_records(client,tx,records,project,database)
    apply(client.transaction())
    return {"status":"created","records":len(records)}

def main():
    guard(os.environ)
    username=input("Usuário comercial do fundador: ").strip()
    password=getpass.getpass("Nova senha (mínimo 16 caracteres): ")
    if getpass.getpass("Confirme a senha: ")!=password:
        raise BootstrapError("Passwords do not match")
    require_password(password,16)
    username_key(username)
    if input("Digite CRIAR FUNDADOR para confirmar: ")!="CRIAR FUNDADOR":
        print("Cancelado")
        return
    client=create_commercial_client()
    try:
        print(bootstrap_founder(client,username,password)["status"])
    finally:
        client.close()

if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        print("Provisionamento recusado ("+type(exc).__name__+")")
        raise SystemExit(1) from None
