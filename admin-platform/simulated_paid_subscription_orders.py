"""Emulator-only monthly renewal after a trusted simulated payment."""
import re
import time
from google.cloud import firestore
from firestore_wallet_simulation import _guard

def fulfill(client, payment_id, timestamp=None):
    _guard(client)
    if not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,76}", payment_id):
        raise ValueError("Invalid simulated payment")
    now = int(time.time()) if timestamp is None else timestamp
    if type(now) is not int or now < 0:
        raise ValueError("Invalid timestamp")
    order = client.collection("sim_paid_subscription_orders").document(payment_id)
    receipt = client.collection("sim_subscription_fulfillments").document(payment_id)
    @firestore.transactional
    def apply(tx):
        row = order.get(transaction=tx).to_dict() or {}
        if row.get("environment") != "simulation" or row.get("status") != "verified_paid" or row.get("payment_id") != payment_id:
            raise ValueError("Payment not verified in simulation")
        buyer, seller = row.get("buyer"), row.get("seller")
        if any(not isinstance(v,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}",v) for v in (buyer,seller)) or buyer == seller:
            raise ValueError("Invalid order parties")
        expected = {"buyer":buyer,"seller":seller,"environment":"simulation","days":30}
        old = receipt.get(transaction=tx).to_dict()
        if old is not None:
            if any(old.get(k) != v for k,v in expected.items()):
                raise ValueError("Conflicting renewal")
            return {"renewed":False,"replayed":True,"paid_until":old["paid_until"]}
        accounts = client.collection("sim_subscription_accounts")
        target_ref = accounts.document(buyer)
        target = target_ref.get(transaction=tx).to_dict() or {}
        source = accounts.document(seller).get(transaction=tx).to_dict() or {}
        if target.get("seller") != seller or target.get("mode") != "monthly" or target.get("active") is not True or source.get("active") is not True:
            raise ValueError("Invalid simulated subscription relationship")
        expiry = target.get("paid_until",0)
        if type(expiry) is not int or expiry < 0:
            raise ValueError("Invalid expiry")
        renewed = max(now,expiry)+30*86400
        if source.get("unlimited") is not True:
            seller_expiry = source.get("paid_until")
            if type(seller_expiry) is not int or seller_expiry < renewed:
                raise ValueError("Insufficient superior subscription duration")
        tx.update(target_ref,{"paid_until":renewed})
        tx.create(receipt,{**expected,"paid_until":renewed,"created_at":now})
        return {"renewed":True,"replayed":False,"paid_until":renewed}
    return apply(client.transaction())
