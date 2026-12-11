"""Reseller referral codes: authenticated issuance and public resolution."""
import re
import secrets
import time
from google.cloud import firestore
from firestore_auth import ref, session_actor, account_chain, AuthError

APPS=("original","pro","premium","ultra_hd")

class ReferralError(Exception):
    pass

def get_or_create_code(client, token):
    t=int(time.time())
    for attempt in range(5):
        candidate="IVE-"+secrets.token_hex(8).upper()
        @firestore.transactional
        def apply(tx):
            ident,actor=session_actor(client,tx,token,t)
            owner=ref(client,"seller_referrals",ident)
            existing=owner.get(transaction=tx).to_dict()
            if existing:
                code=existing["code"]
                idx=ref(client,"referral_codes",code).get(transaction=tx).to_dict()
                if not idx or idx.get("seller_id")!=ident:
                    raise ReferralError("Invalid referral index")
                return code
            index=ref(client,"referral_codes",candidate)
            if index.get(transaction=tx).exists:
                return None
            tx.create(owner,{"code":candidate,"seller_id":ident,"created_at":t})
            tx.create(index,{"seller_id":ident,"created_at":t})
            return candidate
        code=apply(client.transaction())
        if code:
            return {"code":code,"apps":[{"id":app,"path":"/d/"+code+"/"+app} for app in APPS]}
    raise ReferralError("Could not allocate code; retry")

def resolve_in_transaction(client,tx,code,app,t):
    if not isinstance(code,str) or not re.fullmatch(r"IVE-[A-F0-9]{16}",code) or app not in APPS:
        raise ReferralError("Invalid referral")
    index=ref(client,"referral_codes",code).get(transaction=tx).to_dict()
    if not index:
        raise ReferralError("Unknown referral")
    ident=index["seller_id"]
    account_chain(client,tx,ident,t)
    owner=ref(client,"seller_referrals",ident).get(transaction=tx).to_dict()
    if not owner or owner.get("code")!=code:
        raise ReferralError("Invalid referral index")
    return {"seller_id":ident,"app":app,"code":code}

def resolve_referral(client,code,app):
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        return resolve_in_transaction(client,tx,code,app,t)
    return apply(client.transaction())
