"""Explicit commercial identities for verified panel accounts. No login or payment provisioning."""
import hashlib
import os
import re
import time
from contextlib import closing

ROLES = {"chef_master","ultra_master","master_revenda"}


def roots():
    return (os.getenv("IVEPLAY_INBOX_PANEL_FOUNDER_ID",""),
            os.getenv("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID",""))


def identity(ident,actor,*,private=None,tx=None):
    """Resolve a private panel. Nested sellers require their actual, active chain."""
    panel,_=roots()
    parent=actor.get("parent_id")
    if parent!=panel:
        if (private is None or not isinstance(parent,str) or not re.fullmatch("[a-f0-9]{32}",parent)
                or not isinstance(ident,str) or not re.fullmatch("[a-f0-9]{32}",ident)):
            return None
        from firestore_auth import account_chain, AuthError
        from founder_sale_inbox import pinned
        try:
            chain=account_chain(private,tx,ident,int(time.time()))
        except AuthError:
            return None
        if (not panel or panel not in chain or chain[panel].get("role")!="super_admin"
                or not pinned(private,panel,tx) or chain[ident]!=actor
                or any(row.get("id")!=key or row.get("source") is not None
                       for key,row in chain.items() if key!=panel)):
            return None
    return _seller_key(ident,actor,parent)


def _seller_key(ident,actor,parent):
    panel,root=roots()
    if (not panel or not root or ident in (panel,root) or not isinstance(ident,str)
            or not re.fullmatch("[a-f0-9]{32}",ident) or actor.get("id")!=ident
            or actor.get("source") is not None or actor.get("role") not in ROLES
            or actor.get("status")!="active" or actor.get("parent_id")!=parent
            or type(actor.get("created_at")) is not int or actor["created_at"]<=0
            or actor.get("mode") not in ("monthly","credits")):
        return None
    expiry=actor.get("expires_at")
    if expiry is not None and (type(expiry) is not int or expiry<=time.time()):
        return None
    if actor["mode"]=="monthly" and not expiry:
        return None
    material=":".join(("panel-v1",panel,root,ident,actor["role"],actor["mode"],str(actor["created_at"])))
    # Keep existing direct identifiers byte-for-byte unchanged.
    if parent!=panel:
        if not isinstance(parent,str) or not re.fullmatch("[a-f0-9]{32}",parent) or parent in (root,ident):
            return None
        material+=":parent:"+parent
    seller=hashlib.sha256(material.encode()).hexdigest()[:32]
    return seller if seller!=root else None


def owner_valid(db,seller):
    from founder_sale_inbox import pinned
    panel,root=roots()
    # Legacy founder verification uses the commercial root lock.
    if not root:
        root=seller
    if not seller or not pinned(db,root):
        return False
    def account(key):
        return db.collection("accounts").document(key).get(timeout=3,retry=None).to_dict() or {}
    founder=account(root)
    if (founder.get("role")!="super_admin" or founder.get("status")!="active"
            or founder.get("source")!="commercial_bootstrap_v1" or founder.get("id")!=root
            or founder.get("parent_id") is not None or founder.get("expires_at") is not None):
        return False
    if seller==root:
        return True
    row=account(seller)
    return (row.get("id")==seller and row.get("parent_id")==root and row.get("source")=="commercial_account_v1"
            and row.get("panel_root")==panel and linked_id(row)==seller)


def linked_id(row):
    panel,_=roots()
    parent=row.get("panel_parent_id",panel)
    return _seller_key(row.get("panel_id"),dict(id=row.get("panel_id"),role=row.get("role"),
        mode=row.get("mode"),parent_id=parent,created_at=row.get("panel_created_at"),
        expires_at=row.get("expires_at"),status=row.get("status")),parent)


def private_client():
    from google.cloud import firestore
    from google.oauth2 import service_account
    from firestore_private_preflight import verify_private_database
    if os.getenv("FIRESTORE_EMULATOR_HOST"):
        raise ValueError("Unexpected environment")
    cred=service_account.Credentials.from_service_account_file("/etc/secrets/firebase-service-account.json")
    db=firestore.Client(project="iveplay",credentials=cred)
    verify_private_database(db, panel_only=True)
    return db


def verify_before_reservation(seller):
    from founder_sale_inbox import pinned
    from mac_commercial_client import create_commercial_client
    panel,root=roots()
    if seller==root:
        return
    with closing(create_commercial_client()) as db:
        if not owner_valid(db,seller):
            raise ValueError("Unlinked seller")
        ident=db.collection("accounts").document(seller).get(timeout=3,retry=None).to_dict()["panel_id"]
    with closing(private_client()) as db:
        from firestore_auth import account_chain
        chain=account_chain(db,None,ident,int(time.time()))
        if not pinned(db,panel) or panel not in chain or identity(ident,chain[ident],private=db)!=seller:
            raise ValueError("Inactive panel")


def plan(ident,actor,credits,now,*,private=None,tx=None):
    key=identity(ident,actor,private=private,tx=tx)
    if not key or credits.get("account_id")!=ident or type(credits.get("balance")) is not int or credits["balance"]<0:
        raise ValueError("Invalid panel")
    until=credits.get("unlimited_until")
    if until is not None and (type(until) is not int or until<0):
        raise ValueError("Invalid term")
    if actor["mode"]=="monthly" and until!=actor["expires_at"]:
        raise ValueError("Different subscription terms")
    if actor["mode"]=="credits" and until:
        raise ValueError("Unexpected subscription")
    panel,root=roots()
    return key,dict(accounts=dict(id=key,role=actor["role"],status="active",parent_id=root,
        mode=actor["mode"],expires_at=actor.get("expires_at"),created_at=now,source="commercial_account_v1",
        panel_root=panel,panel_id=ident,panel_created_at=actor["created_at"],
        **({"panel_parent_id":actor["parent_id"]} if actor["parent_id"]!=panel else {}),
        **({"metered_panel":True} if actor.get("metered_panel") is True else {})),
        commercial_wallets=dict(seller_id=key,environment="production",currency="BRL",available_cents=0,reserved_cents=0,revision=0),
        credit_wallets=dict(account_id=key,balance=0,unlimited_until=until))


def onboard(*,commit=False,expected=None):
    """Operator only. Check the whole approved batch before creating missing documents."""
    from google.cloud import firestore
    from founder_sale_inbox import panel_binding,pinned
    from mac_commercial_client import create_commercial_client
    from mac_commercial_preflight import verify_commercial_configuration
    panel,root=roots()
    now=int(time.time())
    with closing(private_client()) as src, closing(create_commercial_client()) as db:
        actor=src.collection("accounts").document(panel).get().to_dict()
        if not root or panel_binding(src,None,panel,actor)!=root or not owner_valid(db,root):
            raise ValueError("Unverified roots")
        rows={}
        for doc in src.collection("accounts").where("parent_id","==",panel).limit(101).stream():
            a=doc.to_dict()
            if not identity(doc.id,a):
                continue
            credits=src.collection("credit_wallets").document(doc.id).get().to_dict() or {}
            seller,data=plan(doc.id,a,credits,now)
            if seller in rows:
                raise ValueError("Duplicate")
            rows[seller]=data
        if sorted((v["accounts"]["role"],v["accounts"]["mode"]) for v in rows.values())!=[
                ("chef_master","monthly"),("ultra_master","credits"),("ultra_master","monthly")]:
            raise ValueError("Review panel inventory")
        import json
        fingerprint=hashlib.sha256(json.dumps([{**rows[k]["accounts"],"created_at":0} for k in sorted(rows)],
                                               sort_keys=True).encode()).hexdigest()
        if commit and expected!=fingerprint:
            raise ValueError("Review required")
        project,database=verify_commercial_configuration(os.environ,db)
        @firestore.transactional
        def apply(tx):
            marker=db.collection("system").document("commercial_guard").get(transaction=tx).to_dict()
            if (marker!={"purpose":"iveplay-commercial","project":project,"database":database,"synthetic_data_only":False}
                    or db.collection("system").document("homologation_guard").get(transaction=tx).exists
                    or not pinned(db,root,tx)):
                raise ValueError("Invalid guard")
            changes=[]
            for key,records in rows.items():
                docs={name:db.collection(name).document(key) for name in records}
                current={name:d.get(transaction=tx).to_dict() for name,d in docs.items()}
                if all(v is None for v in current.values()):
                    changes.extend((docs[name],value) for name,value in records.items())
                elif (not all(current.values()) or
                      any(current["accounts"].get(k)!=v for k,v in records["accounts"].items() if k!="created_at")
                      or current["commercial_wallets"].get("seller_id")!=key
                      or current["credit_wallets"].get("account_id")!=key):
                    raise ValueError("Conflicting records")
            if commit:
                for ref,value in changes:
                    tx.create(ref,value)
            return {"panels":len(rows),"new_documents":len(changes),"commit":commit,"review":fingerprint}
        return apply(db.transaction())
