"""Authenticate a production order notification. Never authorize credit from the notice."""
import hashlib
import hmac
import re

def resource_notice(ids, request_id, signature, body, *, seller, secret, now):
    if (not isinstance(secret,str) or len(secret)<16 or not isinstance(seller,str)
            or not re.fullmatch(r"[1-9][0-9]{0,19}",seller)
            or not isinstance(ids,list) or len(ids)!=1 or not isinstance(ids[0],str)
            or not isinstance(body,dict) or body.get("type") not in ("order","payment")
            or not re.fullmatch(r"ORD[A-Z0-9]{20,48}" if body["type"]=="order" else r"[1-9][0-9]{0,23}",ids[0].upper(),re.ASCII)
            or not ids[0].isascii() or ids[0].upper().startswith("ORDTST")
            or not isinstance(request_id,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}",request_id)
            or not isinstance(signature,str) or len(signature)>256):
        return None
    oid=ids[0].upper()
    pairs=[part.strip().partition("=")[::2] for part in signature.split(",")]
    values=dict(pairs)
    if len(pairs)!=2 or set(values)!={"ts","v1"}:
        return None
    ts=values["ts"]
    if (not re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?",ts) or abs(now-int(ts[:10]))>300
            or not re.fullmatch("[a-f0-9]{64}",values["v1"])):
        return None
    message=f"id:{oid.lower()};request-id:{request_id};ts:{ts};"
    expected=hmac.new(secret.encode(),message.encode(),hashlib.sha256).hexdigest()
    if not hmac.compare_digest(values["v1"],expected):
        return None
    if (not isinstance(body,dict) or body.get("live_mode") is not True
            or str(body.get("user_id"))!=seller
            or not isinstance(body.get("data"),dict) or str(body["data"].get("id"))!=oid):
        return None
    return oid

def order_notice(ids,request_id,signature,body,**kwargs):
    if isinstance(body,dict) and body.get("type")=="order":
        return resource_notice(ids,request_id,signature,body,**kwargs)

def receive(repo,request,env,now):
    """Keep only the authenticated resource identifier for independent reconciliation."""
    secret=env.get("MP_PRODUCTION_WEBHOOK_SECRET","")
    seller=env.get("MP_PRODUCTION_SELLER_ID","")
    if len(secret)<16 or not re.fullmatch("[1-9][0-9]{0,19}",seller):
        return "",503
    body=request.get_json(silent=True)
    primary=seller
    if isinstance(body,dict) and env.get("IVEPLAY_MP_RESELLER_CHECKOUT") == "yes":
        seller=str(body.get("user_id"))
    rid=request.headers.get("x-request-id")
    resource=resource_notice(request.args.getlist("data.id"),rid,
        request.headers.get("x-signature"),body,seller=seller,secret=secret,now=now)
    if not resource:
        return "",401
    if seller!=primary:
        from mp_merchants import merchant
        owners=[k[len("MP_AUTHORIZED_SELLER_"):].lower() for k,v in env.items()
                if k.startswith("MP_AUTHORIZED_SELLER_") and v==seller]
        try:
            if not owners:
                from mp_wallet import read,reverse
                owners=[read(reverse(repo.client,seller)).get("owner")]
            if (len(owners)!=1 or not owners[0] or
                    merchant(owners[0],env,repo.client)!=seller):
                return "",401
        except ValueError:
            return "",401
        except Exception:
            return "",503
    topic=body["type"]
    event=hashlib.sha256(f"{seller}:{topic}:{resource}:{rid}".encode()).hexdigest()
    def enqueue(tx):
        doc=repo.client.collection("mp_production_notifications").document(event)
        if not doc.get(transaction=tx).exists:
            tx.create(doc,dict(seller=seller,topic=topic,resource=resource,received_at=now,
                               status="pending_verification"))
    try:
        repo._run(enqueue)
        if topic == "order" and env.get("IVEPLAY_MP_FOUNDER_CHECKOUT") == "yes":
            from flask import current_app
            panel=current_app.extensions.get("panel_pix_notice")
            if panel and env.get("IVEPLAY_MP_PANEL_SALES")=="yes":
                outcome=panel(resource,seller)
                if outcome:
                    return "",503 if outcome=="pending" and body.get("action")=="order.processed" else 200
            wake=current_app.extensions.get("stream_pix_wake")
            if seller==primary and wake and wake(resource,seller):
                return "",200
            from mp_activation import reconcile
            status = reconcile(repo, resource, seller, now, event=event)
            # An early notice can arrive before the order binding commits.
            if status in ("unbound", "pending") and body.get("action") == "order.processed":
                return "",503
    except Exception:
        return "",503
    return "",200
