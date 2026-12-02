"""Internal emulator sale credit; not a payment provider or public API."""
import re
import time
from google.cloud import firestore
from firestore_auth import AuthError, ref, digest
from firestore_wallet_simulation import _guard, FOUNDER

def credit_fixture_sale(client, order_id, event_id):
    _guard(client)
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    if not isinstance(event_id,str) or not re.fullmatch(r"fixture_[A-Za-z0-9_-]{1,80}",event_id):
        raise ValueError("Only synthetic events accepted")
    event_hash=digest(event_id)
    @firestore.transactional
    def apply(tx):
        order_ref=ref(client,"sim_panel_sale_orders",order_id)
        order=order_ref.get(transaction=tx).to_dict()
        event=ref(client,"sim_panel_sale_payment_events",event_hash).get(transaction=tx).to_dict()
        receipt=ref(client,"sim_panel_sale_fulfillments",order_id).get(transaction=tx).to_dict()
        if not order or order.get("status")!="paid_simulation" or order.get("payment_enabled") is not False or not event or event.get("source")!="synthetic_fixture" or not receipt or receipt.get("event_id_hash")!=event_hash:
            raise AuthError("Sale evidence unavailable")
        amount=order["price_cents"]
        seller=order["seller_id"]
        if type(amount) is not int or not 1<=amount<=100000000 or order.get("currency")!="BRL" or event.get("order_id")!=order_id or event.get("charge_id")!=order.get("charge_id") or event.get("amount_cents")!=amount or event.get("currency")!="BRL" or receipt.get("order_id")!=order_id or receipt.get("account_id")!=order.get("account_id"):
            raise AuthError("Sale mismatch")
        charge=ref(client,"sim_panel_sale_charges",order["charge_id"]).get(transaction=tx).to_dict()
        account=ref(client,"accounts",receipt["account_id"]).get(transaction=tx).to_dict()
        seller_row=ref(client,"accounts",seller).get(transaction=tx).to_dict()
        if not charge or charge.get("status")!="paid_simulation" or charge.get("payment_enabled") is not False or charge.get("order_id")!=order_id or charge.get("seller_id")!=seller or charge.get("amount_cents")!=amount or charge.get("currency")!="BRL" or not account or account.get("parent_id")!=seller or account.get("source")!="panel_sale_simulation" or account.get("role")!=order["role"] or not seller_row:
            raise AuthError("Sale ownership mismatch")
        wallet_id=FOUNDER if seller_row["role"]=="super_admin" else seller
        wallet=ref(client,"sim_wallets",wallet_id)
        entry=wallet.collection("sale_entries").document(order_id)
        old=entry.get(transaction=tx).to_dict()
        if old:
            if old.get("amount")!=amount or old.get("event_hash")!=event_hash or old.get("seller_id")!=seller:
                raise AuthError("Credit conflict")
            return old
        if order.get("wallet_credited") is True:
            raise AuthError("Missing credit record")
        balance=wallet.get(transaction=tx).to_dict() or {}
        available=balance.get("available",0)
        reserved=balance.get("reserved",0)
        if type(available) is not int or type(reserved) is not int or min(available,reserved)<0:
            raise AuthError("Invalid wallet")
        result={"kind":"panel_sale","amount":amount,"event_hash":event_hash,"seller_id":seller,
                "order_id":order_id,"created_at":int(time.time()),"mode":"simulation"}
        tx.set(wallet,{"available":available+amount,"reserved":reserved},merge=True)
        tx.create(entry,result)
        tx.update(order_ref,{"wallet_credited":True})
        tx.update(ref(client,"sim_panel_sale_fulfillments",order_id),{"wallet_credited":True})
        return result
    return apply(client.transaction())
