"""Manual confirmed monthly reseller plans. Server-side pilot; no payment processing."""
import re
import time
from google.cloud import firestore
from firestore_activation import ActivationError
from firestore_auth import account_chain, AuthError
from firestore_permissions import can_manage_panel, has_intrinsic_unlimited_credits

def grant_monthly_plan(client, seller_id, buyer_id, request_id, monthly_price_cents, timestamp=None, *, expected_expiry=None):
    if seller_id == buyer_id or not isinstance(request_id,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,64}",request_id):
        raise ActivationError("Invalid request")
    if type(monthly_price_cents) is not int or not 0 <= monthly_price_cents <= 100000000:
        raise ActivationError("Invalid price")
    t=int(time.time()) if timestamp is None else timestamp
    def ref(collection,key):
        return client.collection(collection).document(key)
    @firestore.transactional
    def apply(tx):
        # An expired monthly account must be renewable without requiring its own active session.
        buyer=ref("accounts",buyer_id).get(transaction=tx).to_dict()
        if not buyer or buyer.get("status")!="active" or buyer.get("email_verified") is False:
            raise ActivationError("Inactive account")
        if buyer.get("mode")=="credits":
            raise ActivationError("Credit account does not have a monthly plan")
        parent=buyer.get("parent_id")
        if expected_expiry is not None and (parent != seller_id or buyer.get("mode") != "monthly"):
            raise ActivationError("Only direct monthly customers can be renewed")
        if not parent:
            raise ActivationError("Forbidden plan")
        try:
            chain=account_chain(client,tx,parent,t)
        except AuthError as exc:
            raise ActivationError("Inactive superior account") from exc
        if buyer_id in chain:
            raise ActivationError("Invalid hierarchy")
        from firestore_permissions import valid_parent
        if not valid_parent(chain[parent]["role"],buyer.get("role")):
            raise ActivationError("Invalid hierarchy")
        chain[buyer_id]=buyer
        seller=chain.get(seller_id)
        if not seller or not can_manage_panel(seller_id,seller["role"],buyer_id,buyer["role"],chain):
            raise ActivationError("Forbidden plan")
        from resale_prices import MONTHLY
        if monthly_price_cents != MONTHLY.get(buyer["role"]):
            raise ActivationError("Invalid monthly price")
        event=ref("credit_events",request_id)
        expected={"actor_id":seller_id,"destination_id":buyer_id,"action":"adjustment","monthly_price_cents":monthly_price_cents,"plan_kind":"monthly_unlimited"}
        old=event.get(transaction=tx).to_dict()
        if old:
            if any(old.get(k)!=v for k,v in expected.items()):
                raise ActivationError("Request ID conflict")
            return {"ok":True,"replayed":True,"unlimited_until":old["unlimited_until"]}
        # A retry of the same payment was handled above. Reject a stale second form.
        if expected_expiry is not None and buyer.get("expires_at") != expected_expiry:
            raise ActivationError("Plan changed")
        sw=ref("credit_wallets",seller_id).get(transaction=tx).to_dict() or {}
        bwref=ref("credit_wallets",buyer_id)
        bw=bwref.get(transaction=tx).to_dict() or {}
        # Legacy accounts may have an administrative expiry unrelated to paid unlimited access.
        monthly_account=buyer.get("mode")=="monthly"
        expiry=max(t,bw.get("unlimited_until") or 0,(buyer.get("expires_at") or 0) if monthly_account else 0)+30*86400
        # A superior cannot sell unlimited access beyond its own entitlement.
        if not has_intrinsic_unlimited_credits(seller["role"],seller) and (sw.get("unlimited_until") or 0)<expiry:
            raise ActivationError("Seller plan does not cover requested period")
        for ident, account in chain.items():
            if ident!=buyer_id and account.get("expires_at") is not None and account["expires_at"]<expiry:
                raise ActivationError("Superior account expires before plan")
        tx.set(bwref,{"account_id":buyer_id,"balance":bw.get("balance",0),"unlimited_until":expiry},merge=True)
        account_expiry=expiry if monthly_account else max(expiry,buyer.get("expires_at") or 0)
        tx.update(ref("accounts",buyer_id),{"expires_at":account_expiry})
        tx.set(ref("reseller_subscriptions",buyer_id),{"account_id":buyer_id,"seller_id":seller_id,"monthly_price_cents":monthly_price_cents,"paid_until":expiry})
        tx.create(event,{**expected,"source_id":None,"quantity":1,"created_at":t,"unlimited_until":expiry})
        tx.create(ref("audit_events","plan_"+request_id),{"actor_id":seller_id,"action":"subscription.manual_grant","target_id":buyer_id,"created_at":t})
        notice=client.collection("notification_inboxes").document(buyer_id).collection("items").document("plan_"+request_id)
        tx.create(notice,{"title":"Assinatura renovada","body":"Sua assinatura mensal foi renovada. Consulte a validade no painel.","category":"renewals","created_at":t,"read":False,"push_pending":False})
        return {"ok":True,"unlimited_until":expiry}
    result=apply(client.transaction())
    if not result.get("replayed"):
        try:
            from notification_fcm import send_notice
            send_notice(client,buyer_id,"renewals",notice_kind="subscription_renewed")
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("subscription_push_failed type=%s",type(exc).__name__)
    return result
