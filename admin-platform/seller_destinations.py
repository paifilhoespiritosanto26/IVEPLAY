"""Seller-owned payout destinations. No transfers and no balance mutations."""
import os
import json
import re
import time
from contextlib import closing
from cryptography.fernet import Fernet

PIX = {"cpf":r"[0-9]{11}", "cnpj":r"[0-9]{14}", "phone":r"\+55[0-9]{10,11}",
       "email":r"[^\s@]+@[^\s@]+\.[^\s@]+",
       "random":r"[a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}"}
BANK = {"bank":r"[0-9]{3}", "agency":r"[0-9]{1,8}", "number":r"[0-9]{1,20}",
        "digit":r"[0-9Xx]", "type":r"checking|savings",
        "document":r"[0-9]{11}|[0-9]{14}", "holder":r"[^\x00-\x1f<>]{3,100}"}


def validate(method, data):
    if method not in ("pix","bank") or not isinstance(data,dict):
        raise ValueError("Invalid destination")
    rules=BANK
    if method=="pix":
        kind=data.get("type")
        if not isinstance(kind,str) or kind not in PIX:
            raise ValueError("Invalid key type")
        rules={"type":kind,"key":PIX[kind]}
    if set(rules)!=set(data) or any(not isinstance(data[k],str) or len(data[k])>100
            or data[k]!=data[k].strip() or not re.fullmatch(pattern,data[k])
            for k,pattern in rules.items()):
        raise ValueError("Invalid destination")
    if method=="bank" and (int(data["bank"])==0 or int(data["number"])==0):
        raise ValueError("Invalid bank")
    if method=="bank" or data["type"] in ("cpf","cnpj"):
        digits=data["document"] if method=="bank" else data["key"]
        if len(set(digits))<2:
            raise ValueError("Invalid document")
        for pos in (len(digits)-2,len(digits)-1):
            weights=range(pos+1,1,-1) if len(digits)==11 else [((pos-1-j)%8)+2 for j in range(pos)]
            check=11-sum(int(n)*w for n,w in zip(digits[:pos],weights))%11
            if int(digits[pos])!=(0 if check>=10 else check):
                raise ValueError("Invalid document")


def register(app, private):
    from flask import request, jsonify
    from google.cloud import firestore
    from werkzeug.security import check_password_hash
    import firestore_auth as auth
    from founder_sale_inbox import panel_binding
    from commercial_resellers import owner_valid
    from mac_commercial_client import create_commercial_client
    from mac_commercial_preflight import verify_commercial_configuration

    @app.route("/api/wallet/destination",methods=["GET","PUT"])
    def destination():
        if not os.getenv("IVEPLAY_PAYOUT_DESTINATION_V1"):
            return jsonify(error="unavailable"),503
        header=request.headers.get("Authorization","")
        if not header.startswith("Bearer ") or len(header)>300:
            raise auth.AuthError("Invalid session")
        write=request.method=="PUT"
        now=int(time.time())
        if write:
            if (request.headers.get("Origin")!="https://iveplay-painel-homologacao.onrender.com"
                    or not 0 < (request.content_length or 0)<=4096):
                return jsonify(error="invalid"),400
            data=request.get_json(silent=True)
            if not isinstance(data,dict) or set(data)!={"method","destination","password"}:
                return jsonify(error="invalid"),400
            validate(data["method"],data["destination"])
            auth.require_password(data["password"],1)
        @firestore.transactional
        def identify(tx):
            ident,actor=auth.session_actor(private,tx,header[7:],int(time.time()))
            seller=panel_binding(private,tx,ident,actor)
            if not seller:
                raise auth.AuthError("Unlinked")
            if write:
                limit=auth.ref(private,"destination_limits",ident)
                row=limit.get(transaction=tx).to_dict() or {}
                start,count=row.get("start",0),row.get("count",0)
                if now-start>=900:
                    start,count=now,0
                if count>=8:
                    return None,None
                tx.set(limit,{"start":start,"count":count+1})
            return seller,actor["password_hash"]
        seller,password_hash=identify(private.transaction())
        if not seller:
            return jsonify(error="limited"),429
        if write and not check_password_hash(password_hash,data["password"]):
            return jsonify(error="denied"),403
        with closing(create_commercial_client()) as db:
            verify_commercial_configuration(os.environ,db)
            if not owner_valid(db,seller):
                raise auth.AuthError("Owner unavailable")
            doc=db.collection("seller_payout_destinations").document(seller)
            if write:
                method=data["method"]
                payload=json.dumps(dict(seller=seller,method=method,destination=data["destination"]),sort_keys=True)
                sealed=Fernet(os.environ["IVEPLAY_PAYOUT_DESTINATION_V1"].encode()).encrypt(payload.encode())
                @firestore.transactional
                def save(tx):
                    existing=doc.get(transaction=tx).to_dict()
                    if existing is not None and existing.get("seller_id")!=seller:
                        raise auth.AuthError("Owner changed")
                    tx.set(doc,{"seller_id":seller,method:sealed.decode(),method+"_at":now},merge=True)
                    tx.create(db.collection("seller_payout_audit").document(),
                              {"seller_id":seller,"method":method,"at":now,"action":"destination_saved"})
                save(db.transaction())
            saved=doc.get().to_dict() or {}
            if saved and saved.get("seller_id")!=seller:
                raise auth.AuthError("Wrong owner")
            response=jsonify(pix=bool(saved.get("pix")),bank=bool(saved.get("bank")),transfers_enabled=False)
            response.headers["Cache-Control"]="no-store"
            return response
