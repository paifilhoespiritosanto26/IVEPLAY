"""Firestore credit transfer pilot. Server-side only; not connected to HTTP routes."""
import re
import time
from google.cloud import firestore
from firestore_activation import ActivationError

def transfer_credits(client, actor_id, target_id, quantity, request_id, timestamp=None):
    if type(quantity) is not int or not 1 <= quantity <= 1000000:
        raise ActivationError("Invalid quantity")
    if not isinstance(request_id,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,64}",request_id):
        raise ActivationError("Invalid request ID")
    if actor_id == target_id:
        raise ActivationError("Cannot transfer to self")
    t=int(time.time()) if timestamp is None else timestamp
    def ref(collection,key):
        return client.collection(collection).document(key)
    @firestore.transactional
    def apply(tx):
        def chain(key):
            seen={}
            while key:
                if key in seen:
                    raise ActivationError("Invalid hierarchy")
                a=ref("accounts",key).get(transaction=tx).to_dict()
                if not a or a.get("status")!="active" or (a.get("expires_at") is not None and a["expires_at"]<=t):
                    raise ActivationError("Inactive account")
                if a.get("role") not in ("super_admin","ultra_master","master_revenda"):
                    raise ActivationError("Invalid role")
                seen[key]=a
                parent=a.get("parent_id")
                if not parent:
                    if a.get("role")!="super_admin":
                        raise ActivationError("Invalid root")
                    return seen
                if a.get("role")=="super_admin":
                    raise ActivationError("Invalid hierarchy")
                key=parent
            raise ActivationError("Invalid hierarchy")
        a=chain(actor_id)[actor_id]
        if a["role"] not in ("super_admin","ultra_master") or actor_id not in chain(target_id):
            raise ActivationError("Forbidden transfer")
        event=ref("credit_events",request_id)
        old=event.get(transaction=tx).to_dict()
        expected={"actor_id":actor_id,"source_id":actor_id,"destination_id":target_id,"quantity":quantity,"action":"transfer"}
        if old:
            if any(old.get(k)!=v for k,v in expected.items()):
                raise ActivationError("Request ID conflict")
            return {"ok":True,"replayed":True}
        source=ref("credit_wallets",actor_id)
        target=ref("credit_wallets",target_id)
        sw=source.get(transaction=tx).to_dict() or {}
        tw=target.get(transaction=tx).to_dict() or {}
        sb=sw.get("balance",0)
        tb=tw.get("balance",0)
        if any(type(v) is not int or v<0 for v in (sb,tb)):
            raise ActivationError("Invalid balance")
        unlimited=a["role"]=="super_admin" or (a["role"]=="ultra_master" and (sw.get("unlimited_until") or 0)>t)
        if not unlimited and sb<quantity:
            raise ActivationError("Insufficient credits")
        if not unlimited:
            tx.update(source,{"balance":sb-quantity})
        tx.set(target,{"account_id":target_id,"balance":tb+quantity},merge=True)
        tx.create(event,{**expected,"installation_id":None,"created_at":t})
        tx.create(ref("audit_events","transfer_"+request_id),{"actor_id":actor_id,"action":"credit.transfer","target_id":target_id,"created_at":t})
        return {"ok":True}
    return apply(client.transaction())
