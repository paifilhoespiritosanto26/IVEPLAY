"""Emulator-only fulfillment of trusted simulated paid credit orders."""
import re
import time
from google.cloud import firestore
from firestore_wallet_simulation import _guard

def fulfill(client, payment_id):
    _guard(client)
    if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,76}", payment_id):
        raise ValueError("Invalid simulated payment")
    order = client.collection("sim_paid_credit_orders").document(payment_id)
    receipt = client.collection("sim_credit_fulfillments").document(payment_id)
    @firestore.transactional
    def apply(tx):
        row = order.get(transaction=tx).to_dict() or {}
        if row.get("environment") != "simulation" or row.get("status") != "verified_paid" or row.get("payment_id") != payment_id:
            raise ValueError("Payment not verified in simulation")
        buyer, seller, quantity = row.get("buyer"), row.get("seller"), row.get("quantity")
        if any(not isinstance(v,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",v) for v in (buyer,seller)) or buyer == seller:
            raise ValueError("Invalid order parties")
        if type(quantity) is not int or not 1 <= quantity <= 1000000:
            raise ValueError("Invalid credit quantity")
        expected = {"buyer":buyer,"seller":seller,"quantity":quantity,"environment":"simulation"}
        previous = receipt.get(transaction=tx).to_dict()
        if previous is not None:
            if any(previous.get(k) != v for k,v in expected.items()):
                raise ValueError("Conflicting simulated fulfillment")
            return {"fulfilled":False,"replayed":True}
        accounts = client.collection("sim_credit_accounts")
        buyer_ref, seller_ref = accounts.document(buyer), accounts.document(seller)
        target = buyer_ref.get(transaction=tx).to_dict() or {}
        source = seller_ref.get(transaction=tx).to_dict() or {}
        if target.get("seller") != seller or target.get("active") is not True or source.get("active") is not True:
            raise ValueError("Invalid simulated customer relationship")
        sb, tb = source.get("balance",0), target.get("balance",0)
        if any(type(v) is not int or v < 0 for v in (sb,tb)):
            raise ValueError("Invalid simulated credit balance")
        if source.get("unlimited") is not True:
            if sb < quantity:
                raise ValueError("Insufficient simulated credits")
            tx.update(seller_ref, {"balance":sb-quantity})
        tx.update(buyer_ref, {"balance":tb+quantity})
        tx.create(receipt,{**expected,"created_at":int(time.time())})
        return {"fulfilled":True,"replayed":False}
    return apply(client.transaction())
