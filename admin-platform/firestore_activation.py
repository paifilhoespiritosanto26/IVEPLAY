"""Firestore pilot: atomic annual activation. Not wired into the live API.
Run only against a dedicated emulator until migration and access tests pass.
"""
import time
from google.cloud import firestore

class ActivationError(Exception):
    pass

def activate_annual(client, actor_id, installation_id, request_id, sale_cents=0, cost_cents=0, timestamp=None):
    if not isinstance(request_id,str) or not 16 <= len(request_id) <= 64 or not all(c.isascii() and (c.isalnum() or c in "_-") for c in request_id):
        raise ActivationError("Invalid request ID")
    if any(type(v) is not int or not 0 <= v <= 100000000 for v in (sale_cents,cost_cents)):
        raise ActivationError("Invalid amount")
    t=int(time.time()) if timestamp is None else timestamp
    def ref(collection, key):
        return client.collection(collection).document(key)
    account=ref("accounts",actor_id)
    device=ref("installations",installation_id)
    wallet=ref("credit_wallets",actor_id)
    event=ref("credit_events",request_id)
    sale=ref("activation_sales",request_id)
    @firestore.transactional
    def apply(tx):
        a=account.get(transaction=tx).to_dict()
        if not a:
            raise ActivationError("Unknown actor")
        seen=set()
        current=a
        current_id=actor_id
        while True:
            if current_id in seen or current.get("status")!="active" or (current.get("expires_at") is not None and current["expires_at"]<=t):
                raise ActivationError("Inactive account")
            seen.add(current_id)
            parent=current.get("parent_id")
            if not parent:
                if current.get("role")!="super_admin":
                    raise ActivationError("Invalid account hierarchy")
                break
            current_id=parent
            current=ref("accounts",parent).get(transaction=tx).to_dict()
            if not current:
                raise ActivationError("Missing parent")
        role=a.get("role")
        if role not in ("super_admin","ultra_master","master_revenda"):
            raise ActivationError("Invalid role")
        d=device.get(transaction=tx).to_dict()
        if not d or (role!="super_admin" and d.get("owner_id")!=actor_id) or d.get("blocked"):
            raise ActivationError("Device unavailable")
        old=event.get(transaction=tx).to_dict()
        if old:
            if any(old.get(k)!=v for k,v in {"actor_id":actor_id,"installation_id":installation_id,"action":"activation","sale_cents":sale_cents,"cost_cents":cost_cents}.items()):
                raise ActivationError("Request ID conflict")
            return {"ok":True,"replayed":True,"expires_at":old["expires_at"]}
        w=wallet.get(transaction=tx).to_dict() or {}
        unlimited=role=="super_admin" or (role in ("ultra_master","master_revenda") and (w.get("unlimited_until") or 0)>t)
        balance=w.get("balance",0)
        if not unlimited and (type(balance) is not int or balance<1):
            raise ActivationError("Insufficient credits")
        expiry=max(t,d.get("expires_at") or 0)+365*86400
        if not unlimited:
            tx.update(wallet,{"balance":balance-1})
        tx.update(device,{"expires_at":expiry,"trial_started_at":d.get("trial_started_at") or t})
        tx.create(event,{"actor_id":actor_id,"source_id":actor_id,"installation_id":installation_id,"quantity":1,"action":"activation","created_at":t,"expires_at":expiry,"sale_cents":sale_cents,"cost_cents":cost_cents})
        tx.create(sale,{"event_id":request_id,"seller_id":actor_id,"installation_id":installation_id,"sale_cents":sale_cents,"cost_cents":cost_cents,"created_at":t})
        tx.create(ref("audit_events","activation_"+request_id),{"actor_id":actor_id,"action":"client.annual_activation","target_id":installation_id,"created_at":t})
        return {"ok":True,"expires_at":expiry}
    return apply(client.transaction())
