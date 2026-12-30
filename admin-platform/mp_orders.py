"""Checkout Pro Orders adapter. Server only, no customer database or test fallback."""
import os, re, json, uuid, hashlib
from urllib.request import build_opener, Request, HTTPRedirectHandler, ProxyHandler
from urllib.parse import urlsplit, parse_qs
from decimal import Decimal

APPS={"original":"ORIGINAL","pro":"PRO","premium":"PREMIUM","ultra_hd":"ULTRA HD"}
PLANS={3:500,6:1000,12:2000}
class Unavailable(ValueError): pass

def require(ok):
    if not ok:
        raise Unavailable("Mercado Pago unavailable")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def api(path,payload=None,key=None,*,token_key="MP_PRODUCTION_ACCESS_TOKEN",delegated=None):
    token=os.environ.get(token_key,"") if delegated is None else delegated
    require(token.startswith("APP_USR-") and not any(c.isspace() for c in token))
    headers={"Authorization":"Bearer "+token,"Accept":"application/json"}
    data=None
    if payload is not None:
        require(path=="/v1/orders" and key and str(uuid.UUID(key))==key)
        headers.update({"X-Idempotency-Key":key,"Content-Type":"application/json"})
        data=json.dumps(payload).encode()
    else:
        require(path=="/users/me" or re.fullmatch("/v1/payments/[1-9][0-9]{0,23}",path)
                or re.fullmatch(r"/v1/payments/search\?external_reference=iveplay-[0-9a-f]{32}&limit=2",path)
                or re.fullmatch("/v1/orders/ORD[A-Z0-9]{20,48}",path))
    req=Request("https://api.mercadopago.com"+path,data=data,headers=headers)
    with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=8) as res:
        require(res.status in (200,201) and res.headers.get_content_type()=="application/json")
        return json.loads(res.read(262144),parse_float=Decimal)

def verify_account(seller,call=api):
    require(re.fullmatch("[1-9][0-9]{0,19}",seller))
    profile=call("/users/me")
    require(str(profile.get("id"))==seller and profile.get("site_id")=="MLB"
            and isinstance(profile.get("tags"),list) and "test_user" not in profile["tags"]
            and (profile.get("status") or {}).get("site_status")=="active")

def draft(app,months,email,reference):
    require(app in APPS and type(months) is int and months in PLANS)
    require(isinstance(email,str) and len(email)<=254 and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email))
    require(re.fullmatch("iveplay-[0-9a-f]{32}",reference))
    amount=f"{PLANS[months]//100}.00"
    return dict(type="online",processing_mode="manual",external_reference=reference,
        total_amount=amount,expiration_time="PT1H",payer=dict(email=email),
        items=[dict(title=f"IVEPLAY {APPS[app]} - {months} meses",quantity=1,unit_price=amount)])

def check(data,seller,reference,months):
    oid=data.get("id")
    require(isinstance(oid,str) and re.fullmatch("ORD[A-Z0-9]{20,48}",oid)
            and not oid.startswith("ORDTST") and data.get("live_mode",True) is True
            and str(data.get("user_id"))==seller and data.get("currency")=="BRL"
            and data.get("type")=="online" and data.get("processing_mode")=="manual"
            and data.get("external_reference")==reference and type(months) is int and months in PLANS
            and money(data["total_amount"])==PLANS[months])
    return oid

def create(seller,app,months,email,reference,call=api):
    payload=draft(app,months,email,reference)
    verify_account(seller,call)
    key=str(uuid.uuid5(uuid.NAMESPACE_URL,"iveplay:mp:orders:"+reference))
    data=call("/v1/orders",payload,key)
    oid=check(data,seller,reference,months)
    url=data.get("checkout_url","")
    require(data.get("status")=="created" and isinstance(url,str) and url.isascii()
            and not re.search(r"[\x00-\x20\\]",url))
    u=urlsplit(url)
    require(u.scheme=="https" and u.netloc=="www.mercadopago.com.br"
            and u.path=="/checkout/v1/redirect" and not u.fragment
            and parse_qs(u.query,keep_blank_values=True,strict_parsing=True)=={"order_id":[oid]})
    return oid,url

def checkout_link(oid):
    require(re.fullmatch("ORD[A-Z0-9]{20,48}",oid) and not oid.startswith("ORDTST"))
    return "https://www.mercadopago.com.br/checkout/v1/redirect?order_id="+oid


def money(value):
    require(re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", str(value)))
    return int(Decimal(str(value))*100)


def inspect_order(oid,seller,reference,months,call=api,*,pix=False,streaming=False):
    require(not streaming or (pix and months is None))
    checkout_link(oid)
    verify_account(seller,call)
    data=call("/v1/orders/"+oid)
    if pix:
        import mp_pix
        require(mp_pix.validate(data,seller,reference,months,streaming=streaming)==oid)
    else:
        require(check(data,seller,reference,months)==oid)
    expected=mp_pix.STREAM_CENTS if streaming else PLANS[months]
    return payment_state(data,expected,pix=pix)


def payment_state(data,expected,*,pix):
    import mp_pix
    tx=data.get("transactions") or {}
    if data.get("status") in ("refunded","charged_back","partially_refunded","in_mediation"):
        return {"status":"review"}
    require(not data.get("refunds") and not tx.get("refunds") and not data.get("chargebacks")
            and not tx.get("chargebacks") and money(data.get("refunded_amount",0))==0)
    payments=tx.get("payments") or []
    require(isinstance(payments,list))
    if (data.get("status") in ("expired","canceled","cancelled") and money(data.get("total_paid_amount",0))==0
            and all(p.get("status") in ("failed","rejected","canceled","cancelled","expired")
                    and money(p.get("paid_amount",0))==0 for p in payments)):
        return {"status":"closed"}
    if data.get("status")!="processed":
        return {"status":"pending", **(mp_pix.display_amount(data,expected) if pix else {})}
    require(data.get("status_detail")=="accredited" and money(data["total_paid_amount"])==expected
            and len(payments)==1)
    p=payments[0]
    if pix:
        method = p.get("payment_method") or {}
        require(method.get("id")=="pix" and method.get("type")=="bank_transfer")
    require(p.get("status")=="processed" and p.get("status_detail")=="accredited"
            and re.fullmatch(r"PAY[A-Z0-9]{20,48}",p.get("id","")) and not p["id"].startswith("PAYTST")
            and money(p["amount"])==money(p["paid_amount"])==expected
            and not p.get("refunds") and not p.get("chargebacks") and money(p.get("refunded_amount",0))==0)
    return {"status":"paid","payment":p["id"],
            "provider_payment_id":str((p.get("reference") or {}).get("id") or p.get("reference_id") or "")}
