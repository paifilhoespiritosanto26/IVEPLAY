"""Seller-controlled Pix verification. No API key, submission or panel admin route.

Only the seller's independent authorization service may construct Owner and
Intent from its verified account, authenticated consent and provider response.
Neither object may come from the webhook body or a panel administrator.
"""
from dataclasses import dataclass
from decimal import Decimal
from hmac import compare_digest
import json
import re


@dataclass(frozen=True)
class Owner:
    seller: str
    account: str
    document: str
    founder_account: str
    token: bytes
    active: bool


@dataclass(frozen=True)
class Intent:
    seller: str
    account: str
    transfer_id: str
    reference: str
    amount: int
    fee: int
    net: int
    ispb: str
    agency: str
    number: str
    digit: str
    approved_at: int
    expires: int
    state: str


def unique(items):
    if len(dict(items)) != len(items):
        raise ValueError("Duplicate field")
    return dict(items)


def money(value):
    if type(value) not in (int,Decimal):
        raise ValueError("Invalid amount")
    d=Decimal(value)
    if not d.is_finite() or d.as_tuple().exponent < -2 or not 0 <= d < 10**10:
        raise ValueError("Invalid cents")
    return int(d*100)


def authorize(owner, token, raw, now, decide_once):
    """decide_once(account, id, check) must read the existing record and
    atomically persist its decision in the seller's store. No new intents.
    Retries must match the same immutable record. No bank execution here.
    """
    refused={"status":"REFUSED"}
    try:
        if (owner.active is not True or not owner.account or not owner.seller
                or not owner.founder_account or owner.account==owner.founder_account
                or not re.fullmatch(r"(?:[0-9]{11}|[0-9]{14})",owner.document)
                or not isinstance(owner.token,bytes) or len(owner.token)<32
                or not compare_digest(owner.token,token)
                or not isinstance(raw,bytes) or not 0<len(raw)<=32768):
            return refused
        event=json.loads(raw,parse_float=Decimal,object_pairs_hook=unique)
        if event["type"]!="TRANSFER":
            return refused
        tx=event["transfer"]
        tid=tx["id"]
        if (not re.fullmatch(r"[a-zA-Z0-9_-]{8,100}",tid)
                or tx["object"]!="transfer" or tx["type"]!="BANK_ACCOUNT"
                or tx["operationType"]!="PIX" or tx["status"]!="PENDING"
                or tx.get("effectiveDate") is not None or tx.get("confirmedDate") is not None):
            return refused
        bank=tx["bankAccount"]
        if bank["cpfCnpj"]!=owner.document:
            return refused
        destination=(bank["bank"]["ispb"],bank["agency"],bank["account"],bank["accountDigit"])
        if not all(type(s) is str and s.strip() for s in destination):
            return refused
        values=tuple(money(tx[k]) for k in ("value","transferFee","netValue"))

        def check(row):
            return (isinstance(row,Intent) and row.state in ("AWAITING_AUTH","AUTHORIZED")
                    and (row.seller,row.account,row.transfer_id)==(owner.seller,owner.account,tid)
                    and row.reference and tx.get("externalReference",row.reference)==row.reference
                    and row.approved_at<=now<row.expires<=row.approved_at+180
                    and all(type(v) is int for v in (row.amount,row.fee,row.net))
                    and 0<row.net<=row.amount and 0<=row.fee<row.amount
                    and row.net in (row.amount,row.amount-row.fee)
                    and values==(row.amount,row.fee,row.net)
                    and destination==(row.ispb,row.agency,row.number,row.digit))

        if decide_once(owner.account,tid,check) is True:
            return {"status":"APPROVED"}
    except Exception:
        # Never expose webhook content, account details or secrets.
        pass
    return refused


def register(app, resolve_owner, decide_once, clock):
    """Mount only on the independent seller service. Resolve from local
    configuration, never from request parameters. No shared founder token.
    """
    from flask import request, jsonify

    @app.post("/asaas/authorize-pix")
    def validate_pix():
        response={"status":"REFUSED"}
        try:
            if (request.is_json and 0 < (request.content_length or 0) <= 32768
                    and not request.query_string):
                token=request.headers.get("asaas-access-token","").encode("ascii")
                response=authorize(resolve_owner(),token,request.get_data(cache=False),
                                   clock(),decide_once)
        except Exception:
            pass
        result=jsonify(response)
        result.headers["Cache-Control"]="no-store"
        return result
