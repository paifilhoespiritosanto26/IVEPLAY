"""Bounded login attempts for the emulator pilot; no proxy headers trusted."""
import hashlib
import ipaddress
import time
from google.cloud import firestore
from firestore_auth import ref

WINDOW=300
ACCOUNT_LIMIT=8
SOURCE_LIMIT=40

def reserve_login_attempt(client, username, source, now=None):
    """Count every attempt before password hashing, atomically across both keys."""
    now=int(time.time()) if now is None else now
    try:
        source=str(ipaddress.ip_address(source))
    except (ValueError,TypeError):
        source="unknown"
    user=username.lower() if isinstance(username,str) and 1<=len(username)<=80 else "invalid"
    def key(value):
        return hashlib.sha256(value.encode("utf-8")).hexdigest()
    bucket=now//WINDOW
    @firestore.transactional
    def apply(tx):
        docs=[(ref(client,"login_attempt_limits",key("pair:"+source+":"+user)),ACCOUNT_LIMIT),
              (ref(client,"login_attempt_limits",key("source:"+source)),SOURCE_LIMIT)]
        pending=[]
        for doc,limit in docs:
            row=doc.get(transaction=tx).to_dict() or {}
            count=row.get("count",0) if row.get("bucket")==bucket else 0
            if type(count) is not int or count<0 or count>=limit:
                return False,WINDOW-now%WINDOW
            pending.append((doc,count+1))
        for doc,count in pending:
            tx.set(doc,{"bucket":bucket,"count":count,"expires_at":(bucket+1)*WINDOW})
        return True,0
    return apply(client.transaction())
