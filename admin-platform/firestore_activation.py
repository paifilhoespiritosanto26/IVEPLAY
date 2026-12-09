"""Firestore pilot: atomic annual activation. Not wired into the live API.
Run only against a dedicated emulator until migration and access tests pass.
"""
import time
from google.cloud import firestore
from firestore_auth import account_chain, AuthError
from firestore_permissions import has_intrinsic_unlimited_credits

class ActivationError(Exception):
    pass

def activate_annual(client, actor_id, installation_id, request_id, sale_cents=0, cost_cents=0, timestamp=None, *, plan_months=None):
    from firestore_devices import MAC_LICENSE_PLANS
    if plan_months is not None and (type(plan_months) is not int or plan_months not in MAC_LICENSE_PLANS):
        raise ActivationError("Invalid MAC plan")
    duration_days = MAC_LICENSE_PLANS[plan_months][0] if plan_months is not None else 365
    if plan_months is not None and (sale_cents != 0 or cost_cents != 0):
        raise ActivationError("Plan amounts are set by the server")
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
        try:
            a=account_chain(client,tx,actor_id,t)[actor_id]
        except AuthError as exc:
            raise ActivationError("Inactive account") from exc
        role=a["role"]
        d=device.get(transaction=tx).to_dict()
        if not d or d.get("owner_id")!=actor_id or d.get("blocked") or d.get("retired") or d.get("archived_at"):
            raise ActivationError("Device unavailable")
        w=wallet.get(transaction=tx).to_dict() or {}
        unlimited=has_intrinsic_unlimited_credits(role) or (w.get("unlimited_until") or 0)>t
        actual_sale = MAC_LICENSE_PLANS[plan_months][1] if plan_months is not None else sale_cents
        actual_cost = (0 if unlimited else 250) if plan_months is not None else cost_cents
        old=event.get(transaction=tx).to_dict()
        if old:
            if any(old.get(k)!=v for k,v in {"actor_id":actor_id,"installation_id":installation_id,"action":"activation","sale_cents":actual_sale,"cost_cents":actual_cost}.items()):
                raise ActivationError("Request ID conflict")
            if old.get("plan_months") != plan_months:
                raise ActivationError("Request ID conflict")
            return {"ok":True,"replayed":True,"expires_at":old["expires_at"]}
        balance=w.get("balance",0)
        if not unlimited and (type(balance) is not int or balance<1):
            raise ActivationError("Insufficient credits")
        expiry=max(t,d.get("expires_at") or 0)+duration_days*86400
        if not unlimited:
            tx.update(wallet,{"balance":balance-1})
        tx.update(device,{"expires_at":expiry,"trial_started_at":d.get("trial_started_at") or t,"license_kind":"paid",**({"last_plan_months":plan_months} if plan_months is not None else {})})
        tx.create(event,{"actor_id":actor_id,"source_id":actor_id,"installation_id":installation_id,"quantity":1,"action":"activation","created_at":t,"expires_at":expiry,"sale_cents":actual_sale,"cost_cents":actual_cost,**({"plan_months":plan_months,"duration_days":duration_days} if plan_months is not None else {})})
        tx.create(sale,{"event_id":request_id,"seller_id":actor_id,"installation_id":installation_id,"sale_cents":actual_sale,"cost_cents":actual_cost,"created_at":t,**({"plan_months":plan_months,"duration_days":duration_days} if plan_months is not None else {})})
        tx.create(ref("audit_events","activation_"+request_id),{"actor_id":actor_id,"action":"client.annual_activation","target_id":installation_id,"created_at":t})
        return {"ok":True,"expires_at":expiry}
    return apply(client.transaction())
