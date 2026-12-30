"""Firestore credit transfer pilot. Server-side only; not connected to HTTP routes."""
import re
import time
from google.cloud import firestore
from firestore_activation import ActivationError
from firestore_auth import account_chain, AuthError
from firestore_permissions import has_intrinsic_unlimited_credits, can_manage_panel

def transfer_credits(client, actor_id, target_id, quantity, request_id, timestamp=None, *, unit_price_cents=None):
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
        try:
            a=account_chain(client,tx,actor_id,t)[actor_id]
            targets=account_chain(client,tx,target_id,t)
        except AuthError as exc:
            raise ActivationError("Inactive account") from exc
        if not can_manage_panel(actor_id,a["role"],target_id,targets[target_id]["role"],targets):
            raise ActivationError("Forbidden transfer")
        event=ref("credit_events",request_id)
        old=event.get(transaction=tx).to_dict()
        expected={"actor_id":actor_id,"source_id":actor_id,"destination_id":target_id,"quantity":quantity,"action":"transfer"}
        from resale_prices import credit_terms
        try:
            expected.update(credit_terms(a["role"],quantity,unit_price_cents))
        except ValueError as exc:
            raise ActivationError("Invalid credit price") from exc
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
        unlimited=has_intrinsic_unlimited_credits(a["role"],a) or (a["role"] in ("ultra_master","chef_master") and (sw.get("unlimited_until") or 0)>t)
        if not unlimited and sb<quantity:
            raise ActivationError("Insufficient credits")
        if not unlimited:
            tx.update(source,{"balance":sb-quantity})
        tx.set(target,{"account_id":target_id,"balance":tb+quantity},merge=True)
        tx.create(event,{**expected,"source_debited":not unlimited,"installation_id":None,"created_at":t})
        tx.create(ref("audit_events","transfer_"+request_id),{"actor_id":actor_id,"action":"credit.transfer","target_id":target_id,"created_at":t})
        notice=client.collection("notification_inboxes").document(target_id).collection("items").document("credit_"+request_id)
        tx.create(notice,{"title":"Créditos recebidos","body":f"Você recebeu {quantity} crédito(s). Consulte seu saldo.","category":"credits","created_at":t,"read":False,"push_pending":False})
        return {"ok":True}
    result=apply(client.transaction())
    if not result.get("replayed"):
        try:
            from notification_fcm import send_notice
            send_notice(client,target_id,"credits")
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("credit_push_failed type=%s",type(exc).__name__)
    return result
