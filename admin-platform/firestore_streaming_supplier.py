"""Seller-owned supplier drafts. No activation, credentials or outbound requests."""
import time
import uuid
from google.cloud import firestore
import firestore_auth as auth

def read_draft(client, token):
    @firestore.transactional
    def read(tx):
        ident,_=auth.session_actor(client,tx,token,int(time.time()))
        row=auth.ref(client,"iptv_supplier_drafts",ident).get(transaction=tx).to_dict()
        return row or {"status":"not_configured"}
    return read(client.transaction())

def save_draft(client, token, name):
    if not isinstance(name,str) or not 1<=len(name.strip())<=120 or any(ord(c)<32 for c in name):
        raise ValueError("Invalid supplier name")
    @firestore.transactional
    def write(tx):
        now=int(time.time())
        ident,_=auth.session_actor(client,tx,token,now)
        row={"name":name.strip(),"status":"pending_validation","revision":uuid.uuid4().hex,"updated_at":now}
        tx.set(auth.ref(client,"iptv_supplier_drafts",ident),row)
        return row
    return write(client.transaction())
