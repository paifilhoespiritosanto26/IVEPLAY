"""Emulator-only synthetic payment fixture for an existing MAC activation.
No public route, bank integration, or automatic credit of manual sales.
"""
import re
import time
from google.cloud import firestore
from firestore_auth import AuthError, ref, digest
from firestore_wallet_simulation import _guard, FOUNDER

def credit_fixture_mac_sale(client, activation_id, event_id, amount_cents, currency):
    _guard(client)
    if not isinstance(activation_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,64}",activation_id):
        raise ValueError("Invalid activation")
    if not isinstance(event_id,str) or not re.fullmatch(r"fixture_[A-Za-z0-9_-]{1,80}",event_id):
        raise ValueError("Synthetic payment required")
    if type(amount_cents) is not int or not 1<=amount_cents<=100000000 or currency!="BRL":
        raise ValueError("Invalid synthetic payment")
    event_hash=digest("mac-payment:"+event_id)
    entry_id=digest("mac-sale:"+activation_id)
    @firestore.transactional
    def apply(tx):
        sale=ref(client,"activation_sales",activation_id).get(transaction=tx).to_dict()
        event=ref(client,"credit_events",activation_id).get(transaction=tx).to_dict()
        if not sale or not event or sale.get("event_id")!=activation_id or event.get("action")!="activation" or sale.get("seller_id")!=event.get("actor_id") or sale.get("installation_id")!=event.get("installation_id") or sale.get("sale_cents")!=amount_cents or event.get("sale_cents")!=amount_cents:
            raise AuthError("Activation payment mismatch")
        seller=sale["seller_id"]
        account=ref(client,"accounts",seller).get(transaction=tx).to_dict()
        if not account or account.get("role") not in ("super_admin","chef_master","ultra_master","master_revenda"):
            raise AuthError("Seller unavailable")
        wallet=ref(client,"sim_wallets",FOUNDER if account["role"]=="super_admin" else seller)
        entry=wallet.collection("sale_entries").document(entry_id)
        proof=ref(client,"sim_mac_payment_events",event_hash)
        old=entry.get(transaction=tx).to_dict()
        previous=proof.get(transaction=tx).to_dict()
        expected={"activation_id":activation_id,"seller_id":seller,"amount":amount_cents,"currency":"BRL","source":"synthetic_fixture"}
        if old or previous:
            if not old or previous!=expected or old.get("event_hash")!=event_hash or old.get("amount")!=amount_cents or old.get("seller_id")!=seller or old.get("kind")!="mac_sale":
                raise AuthError("Payment conflict")
            return old
        balance=wallet.get(transaction=tx).to_dict() or {}
        available,reserved=balance.get("available",0),balance.get("reserved",0)
        if type(available) is not int or type(reserved) is not int or min(available,reserved)<0:
            raise AuthError("Invalid wallet")
        result={"kind":"mac_sale","amount":amount_cents,"seller_id":seller,"event_hash":event_hash,
                "activation_id":activation_id,"created_at":int(time.time()),"mode":"simulation"}
        tx.create(proof,expected)
        tx.create(entry,result)
        tx.set(wallet,{"available":available+amount_cents,"reserved":reserved},merge=True)
        return result
    return apply(client.transaction())
