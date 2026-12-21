"""Single, founder-only Pix withdrawal. Never retry an uncertain POST."""
import os
import json
import time
import re
import secrets
from decimal import Decimal
from urllib.parse import urlencode
from contextlib import closing

BASE = "https://api.asaas.com/v3/"
TYPES = {"phone":"PHONE", "random":"EVP", "email":"EMAIL", "cpf":"CPF", "cnpj":"CNPJ"}
STATES = ("PENDING", "BANK_PROCESSING", "DONE", "CANCELLED", "FAILED")


class Refusal(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise Refusal(reason)


def cents(value):
    require(type(value) in (int, Decimal) and Decimal(value).is_finite()
            and abs(value) < 10**10 and int(value*100) == value*100, "amount")
    return int(value*100)


def check_funds(get, amount):
    balance = cents(get("finance/balance", "balance")["balance"])
    require(balance >= amount, "insufficient")
    # The published rate is a ceiling, not proof of a free monthly transfer.
    rate = cents(get("myAccount/fees/", "fees")["transfer"]["pix"]["feeValue"])
    require(0 <= rate < min(500, amount), "fees")
    require(balance >= amount + rate, "margin")
    return rate


def recipient(get, destination):
    kind = TYPES[destination["type"]]
    key = destination["key"]
    response = get("pix/addressKeys/external?" + urlencode({"type":kind, "key":key}), "recipient")
    owner = response.get("owner") or response.get("bankAccount") or response
    require(isinstance(owner, dict), "recipient")
    name = owner.get("ownerName") or owner.get("name") or response.get("ownerName")
    document = owner.get("cpfCnpj") or response.get("cpfCnpj")
    require(isinstance(name,str) and 2 <= len(name.strip()) <= 160
            and isinstance(document,str) and len(document)>=6, "recipient")
    return dict(name=name.strip(), document=document, key_type=kind, suffix=key[-4:])


def provider_result(data, reference, amount):
    require(data["status"] in STATES and data.get("externalReference")==reference
            and cents(data["value"])==amount and data.get("operationType")=="PIX"
            and re.fullmatch(r"[A-Za-z0-9_-]{8,100}", data["id"]), "uncertain")
    result = dict(amount=amount, state=data["status"], provider_id=data["id"])
    if data.get("transferFee") is not None:
        result["fee"]=cents(data["transferFee"])
    if data.get("netValue") is not None:
        result["net"]=cents(data["netValue"])
    return result


def execute_once(lock, payload, amount, send):
    # A create precondition serializes tabs, processes and restarts. The
    # network request is outside any retryable Firestore transaction.
    reference=payload["externalReference"]
    lock.create(dict(state="RESERVED", reference=reference, created=int(time.time()), amount=amount))
    try:
        result=provider_result(send(payload), reference, amount)
        lock.update(result)
        return result
    except Exception:
        return {"state":"UNCERTAIN"}


def register(app, private):
    from flask import jsonify, request
    from werkzeug.security import check_password_hash
    from cryptography.fernet import Fernet
    from google.cloud import firestore
    import firestore_auth as auth
    from founder_sale_inbox import binding, pinned
    from seller_destinations import validate
    from commercial_resellers import owner_valid
    from mac_commercial_client import create_commercial_client
    from mac_commercial_preflight import verify_commercial_configuration
    from mac_commercial_pix_transport import _key, _request

    def run():
        require(request.headers.get("Origin")=="https://iveplay-painel-homologacao.onrender.com"
                and 0 < (request.content_length or 0) <= 2048, "invalid")
        header=request.headers.get("Authorization","")
        require(header.startswith("Bearer ") and len(header)<300, "session")
        data=request.get_json(silent=True)
        require(isinstance(data,dict), "invalid")
        action=data.get("action")
        confirm=action=="confirm"
        require(action in ("review","confirm","status") and
                set(data)==({"action","ticket","password","amount","max_fee"} if confirm else {"action","amount"} if action=="review" else {"action"}), "invalid")
        amount=data.get("amount")
        if action!="status":
            require(type(amount) is int and 0 < amount < 10**12, "amount")
        if confirm:
            require(type(data["max_fee"]) is int and isinstance(data["ticket"],str)
                    and re.fullmatch(r"[a-f0-9]{48}",data["ticket"]), "invalid")
            auth.require_password(data["password"],1)
        session=header[7:]

        @firestore.transactional
        def identity(tx, count):
            now=int(time.time())
            ident,actor=auth.session_actor(private,tx,session,now)
            seller=binding(ident,actor)
            require(seller and pinned(private,ident,tx), "session")
            if count:
                limits=auth.ref(private,"founder_pix_limits",ident)
                row=limits.get(transaction=tx).to_dict() or {}
                start=row.get("start",0)
                attempts=row.get("attempts",0)
                if now-start>=900:
                    start,attempts=now,0
                require(attempts<8,"limited")
                tx.set(limits,dict(start=start,attempts=attempts+1))
            return seller,actor["password_hash"]

        seller,hashed=identity(private.transaction(),True)
        if confirm:
            require(check_password_hash(hashed,data["password"]), "password")
        with closing(create_commercial_client()) as db:
            verify_commercial_configuration(os.environ,db)
            require(owner_valid(db,seller),"session")
            lock=db.collection("founder_pix_once").document("first_five_brl_v1")
            old=lock.get().to_dict()
            if old is not None:
                if old.get("state") in ("PENDING","BANK_PROCESSING"):
                    try:
                        ref=old["provider_id"]
                        require(re.fullmatch(r"[A-Za-z0-9_-]{8,100}",ref),"invalid")
                        current=provider_result(_request(BASE+"transfers/"+ref,_key(write=True)),old["reference"],old["amount"])
                        require(current["provider_id"]==ref,"uncertain")
                        if current["state"] in ("DONE","FAILED","CANCELLED"):
                            lock.update(current)
                        return current
                    except Exception:
                        return {"state":"UNCERTAIN"}
                return {k:old[k] for k in ("state","amount","fee","net") if k in old}
            if action=="status":
                return {"state":"NEW"}
            doc=db.collection("seller_payout_destinations").document(seller)
            saved=doc.get().to_dict() or {}
            require(saved.get("seller_id")==seller and saved.get("pix"), "destination")
            sealed=saved["pix"]
            payload=json.loads(Fernet(os.environ["IVEPLAY_PAYOUT_DESTINATION_V1"].encode()).decrypt(sealed.encode()))
            require(payload["seller"]==seller and payload["method"]=="pix","destination")
            dest=payload["destination"]
            validate("pix",dest)
            ticket=db.collection("founder_pix_reviews").document(seller)
            if confirm:
                quote=ticket.get().to_dict() or {}
                require(quote.get("expires",0)>time.time() and quote.get("session")==auth.digest(session)
                        and quote.get("ticket")==auth.digest(data["ticket"])
                        and quote.get("destination")==auth.digest(sealed)
                        and quote.get("amount")==amount and quote.get("fee")==data["max_fee"],"expired")
            # All calls use the very same founder credential as the transfer.
            key=_key(write=True)
            def get(path,reason):
                try:
                    return _request(BASE+path,key)
                except Exception:
                    raise Refusal(reason) from None
            fee=check_funds(get, amount)
            receiver=recipient(get,dest)
            proof=auth.digest(json.dumps(receiver,sort_keys=True))
            if not confirm:
                raw=secrets.token_hex(24)
                ticket.set(dict(amount=amount,session=auth.digest(session),ticket=auth.digest(raw),
                                destination=auth.digest(sealed),recipient=proof,fee=fee,expires=int(time.time())+180))
                return dict(state="REVIEW",amount=amount,name=receiver["name"],suffix=receiver["suffix"],fee=fee,ticket=raw)
            require(quote["recipient"]==proof and fee==quote["fee"] and quote["expires"]>time.time(),"expired")
            require(identity(private.transaction(),False)==(seller,hashed),"session")
            require((doc.get().to_dict() or {}).get("pix")==sealed,"expired")
            transfer=dict(value=amount/100,operationType="PIX",pixAddressKey=dest["key"],
                          pixAddressKeyType=receiver["key_type"],externalReference="ive-founder-"+secrets.token_hex(16))
            return execute_once(lock,transfer,amount,lambda body:_request(BASE+"transfers",key,payload=body))

    @app.post("/api/wallet/founder-pix")
    def founder_pix():
        try:
            result=run()
            result.pop("provider_id",None)
        except Refusal as exc:
            result={"state":"BLOCKED","reason":str(exc)}
        except Exception:
            # Do not log provider URLs, passwords, tickets or destination data.
            data=request.get_json(silent=True)
            result={"state":"UNAVAILABLE" if isinstance(data,dict) and data.get("action")=="review" else "UNCERTAIN"}
        if result.get("state")=="DONE":
            from founder_wallet_sync import invalidate
            invalidate()
        response=jsonify(result)
        response.headers["Cache-Control"]="no-store"
        return response
