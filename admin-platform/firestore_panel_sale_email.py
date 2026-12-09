"""Internal emulator email verification fixtures. No SMTP or external delivery."""
import re
import secrets
import time
from google.cloud import firestore
from firestore_auth import AuthError, ref, digest, account_chain
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard
from firestore_panel_sale_confirmation import valid_panel_payment_evidence

def issue_fixture_verification(client, order_id):
    _guard(client)
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    code=secrets.token_urlsafe(32)
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        order=ref(client,"sim_panel_sale_orders",order_id).get(transaction=tx).to_dict()
        receipt=ref(client,"sim_panel_sale_fulfillments",order_id).get(transaction=tx).to_dict()
        if not order or not receipt or order.get("status")!="paid_simulation" or order.get("payment_enabled") is not False or receipt.get("payment_enabled") is not False or receipt.get("order_id")!=order_id or receipt.get("account_id")!=order.get("account_id"):
            raise AuthError("Verification unavailable")
        account_id=receipt["account_id"]
        account=ref(client,"accounts",account_id).get(transaction=tx).to_dict()
        if not account or account.get("source")!="panel_sale_simulation" or account.get("parent_id")!=order["seller_id"] or account.get("role")!=order["role"] or account.get("status")!="pending_email" or account.get("email_verified") is not False:
            raise AuthError("Verification unavailable")
        if not isinstance(account.get("email"),str) or not account["email"].endswith("@example.invalid"):
            raise AuthError("Synthetic recipient required")
        if account.get("expires_at") is not None and account["expires_at"]<=now:
            raise AuthError("Account expired")
        chain=account_chain(client,tx,order["seller_id"],now)
        if not can_create_panel(chain[order["seller_id"]]["role"],account["role"]):
            raise AuthError("Forbidden")
        verification=ref(client,"sim_panel_sale_email_verifications",account_id)
        old=verification.get(transaction=tx).to_dict()
        if old and (old.get("used") or old.get("expires_at",0)>now):
            raise AuthError("Verification already issued")
        tx.set(verification,{"order_id":order_id,"account_id":account_id,"email_hash":digest(account["email"]),
                             "token_hash":digest(code),"expires_at":now+1800,"used":False,"mode":"simulation"})
        return {"verification_code":code,"account_id":account_id,"delivery":"disabled",
                "subject":"IVEPLAY — Confirmação de e-mail (demonstração)",
                "message":"Seu cadastro de teste foi criado. Confirme seu e-mail para concluir a verificação simulada. Nenhuma mensagem real foi enviada.",
                "expires_at":now+1800}
    return apply(client.transaction())

def welcome_preview(role):
    names={"chef_master":"CHEF ULTRA MASTER","ultra_master":"ULTRA MASTER","master_revenda":"MASTER REVENDAS"}
    if role not in names:
        raise ValueError("Invalid role")
    return {"subject":"Bem-vindo ao IVEPLAY — "+names[role],
            "message":"Seu painel de demonstração é "+names[role]+". A liberação depende da confirmação de e-mail e das permissões da sua conta.",
            "delivery":"disabled","mode":"simulation"}

def verify_fixture_email(client, account_id, code):
    """Internal test only. No public route and no actual proof of email delivery."""
    _guard(client)
    if not isinstance(account_id,str) or not re.fullmatch(r"[a-f0-9]{32}",account_id):
        raise ValueError("Invalid account")
    if not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",code):
        raise ValueError("Invalid code")
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        vref=ref(client,"sim_panel_sale_email_verifications",account_id)
        v=vref.get(transaction=tx).to_dict()
        if not v or v.get("account_id")!=account_id or v.get("mode")!="simulation" or v.get("used") is not False or v.get("expires_at",0)<=now or not secrets.compare_digest(v.get("token_hash",""),digest(code)):
            raise AuthError("Verification unavailable")
        aref=ref(client,"accounts",account_id)
        account=aref.get(transaction=tx).to_dict()
        if not account or account.get("source")!="panel_sale_simulation" or account.get("status")!="pending_email" or account.get("email_verified") is not False or not isinstance(account.get("email"),str) or not account["email"].endswith("@example.invalid") or digest(account["email"])!=v.get("email_hash"):
            raise AuthError("Verification unavailable")
        if account.get("expires_at") is not None and account["expires_at"]<=now:
            raise AuthError("Account expired")
        oid=v["order_id"]
        oref=ref(client,"sim_panel_sale_orders",oid)
        order=oref.get(transaction=tx).to_dict()
        fref=ref(client,"sim_panel_sale_fulfillments",oid)
        receipt=fref.get(transaction=tx).to_dict()
        if not order or not receipt or order.get("status")!="paid_simulation" or order.get("payment_enabled") is not False or receipt.get("payment_enabled") is not False or receipt.get("order_id")!=oid or order.get("account_id")!=account_id or receipt.get("account_id")!=account_id or order.get("seller_id")!=account.get("parent_id") or order.get("role")!=account.get("role"):
            raise AuthError("Payment unavailable")
        charge=ref(client,"sim_panel_sale_charges",order["charge_id"]).get(transaction=tx).to_dict()
        event=ref(client,"sim_panel_sale_payment_events",receipt["event_id_hash"]).get(transaction=tx).to_dict()
        if not charge or not event or charge.get("status")!="paid_simulation" or charge.get("payment_enabled") is not False or charge.get("order_id")!=oid or charge.get("seller_id")!=order["seller_id"] or charge.get("amount_cents")!=order["price_cents"] or charge.get("currency")!="BRL" or not valid_panel_payment_evidence(client,tx,order,event) or event.get("order_id")!=oid or event.get("charge_id")!=order["charge_id"] or event.get("amount_cents")!=order["price_cents"] or event.get("currency")!="BRL":
            raise AuthError("Payment unavailable")
        chain=account_chain(client,tx,order["seller_id"],now)
        if not can_create_panel(chain[order["seller_id"]]["role"],account["role"]):
            raise AuthError("Forbidden")
        tx.update(aref,{"status":"active","email_verified":True,"email_verified_at":now})
        tx.update(vref,{"used":True,"used_at":now,"token_hash":firestore.DELETE_FIELD})
        tx.update(oref,{"fulfillment_status":"active_simulation"})
        tx.update(fref,{"status":"active_simulation"})
        tx.create(ref(client,"audit_events",digest("panel-email-verified:"+oid)),{"actor_id":account_id,"target_id":account_id,"action":"panel.email_verified_simulation","created_at":now})
        return {"account_id":account_id,"status":"active_simulation","mode":"simulation","delivery":"disabled"}
    return apply(client.transaction())
