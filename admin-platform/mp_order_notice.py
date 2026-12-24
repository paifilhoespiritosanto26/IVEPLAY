"""Authenticate a production order notification. Never authorize credit from the notice."""
import hashlib
import hmac
import re

def order_notice(ids, request_id, signature, body, *, seller, secret, now):
    if (not isinstance(secret,str) or len(secret)<16 or not isinstance(seller,str)
            or not re.fullmatch(r"[1-9][0-9]{0,19}",seller)
            or not isinstance(ids,list) or len(ids)!=1 or not isinstance(ids[0],str)
            or not re.fullmatch(r"ORD[A-Z0-9]{20,48}",ids[0].upper(),re.ASCII)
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
            or body.get("type")!="order" or str(body.get("user_id"))!=seller
            or not isinstance(body.get("data"),dict) or body["data"].get("id")!=oid):
        return None
    return oid
