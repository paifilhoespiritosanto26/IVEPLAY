"""Atomic fulfillment of trusted paid orders, disposable emulator only."""
import time
from google.cloud import firestore
from firestore_wallet_simulation import _guard, _key, MAX_CENTS

def fulfill_paid_order(client, payment_id, timestamp=None):
    _guard(client)
    payment_id = _key(payment_id)
    if not payment_id.startswith("pay_") or len(payment_id) <= 4:
        raise ValueError("Invalid payment ID")
    now = int(time.time()) if timestamp is None else timestamp
    if type(now) is not int or now < 0:
        raise ValueError("Invalid timestamp")
    def ref(collection,key):
        return client.collection(collection).document(key)
    @firestore.transactional
    def apply(tx):
        order = ref("sim_verified_orders",payment_id).get(transaction=tx).to_dict() or {}
        if order.get("environment") != "simulation" or order.get("status") != "verified_paid" or order.get("payment_id") != payment_id:
            raise ValueError("Unverified simulated order")
        seller,buyer = _key(order.get("seller")),_key(order.get("buyer"))
        kind,amount = order.get("kind"),order.get("amount_cents")
        if seller == buyer or kind not in ("credits","monthly"):
            raise ValueError("Invalid parties or product")
        if type(amount) is not int or not 1 <= amount <= MAX_CENTS or type(order.get("verified_cents")) is not int or order["verified_cents"] != amount:
            raise ValueError("Payment amount mismatch")
        quantity = order.get("quantity") if kind == "credits" else 30
        if type(quantity) is not int or not 1 <= quantity <= 1000000:
            raise ValueError("Invalid quantity")
        expected = dict(seller=seller,buyer=buyer,kind=kind,amount_cents=amount,quantity=quantity,environment="simulation")
        receipt = ref("sim_atomic_fulfillments",payment_id)
        old = receipt.get(transaction=tx).to_dict()
        if old is not None:
            if any(old.get(k) != v for k,v in expected.items()):
                raise ValueError("Conflicting payment")
            return {**old,"replayed":True}
        for collection in ("sim_sale_deposits","sim_credit_fulfillments","sim_subscription_fulfillments","sim_paid_credit_orders","sim_paid_subscription_orders"):
            if ref(collection,payment_id).get(transaction=tx).exists:
                raise ValueError("Payment already assigned")
        wallet_ref = ref("sim_wallets",seller)
        wallet = wallet_ref.get(transaction=tx).to_dict() or {}
        available,reserved = wallet.get("available",0),wallet.get("reserved",0)
        if any(type(v) is not int or v < 0 for v in (available,reserved)):
            raise ValueError("Invalid wallet")
        collection = "sim_credit_accounts" if kind == "credits" else "sim_subscription_accounts"
        source_ref,target_ref = ref(collection,seller),ref(collection,buyer)
        source = source_ref.get(transaction=tx).to_dict() or {}
        target = target_ref.get(transaction=tx).to_dict() or {}
        if source.get("active") is not True or target.get("active") is not True or target.get("seller") != seller:
            raise ValueError("Invalid customer relationship")
        source_update = None
        if kind == "credits":
            sb,tb = source.get("balance",0),target.get("balance",0)
            if any(type(v) is not int or v < 0 for v in (sb,tb)):
                raise ValueError("Invalid credit balance")
            if source.get("unlimited") is not True:
                if sb < quantity:
                    raise ValueError("Insufficient credits")
                source_update = {"balance":sb-quantity}
            target_update = {"balance":tb+quantity}
        else:
            expiry = target.get("paid_until",0)
            if target.get("mode") != "monthly" or type(expiry) is not int or expiry < 0:
                raise ValueError("Invalid monthly subscription")
            renewed = max(now,expiry)+30*86400
            if source.get("unlimited") is not True:
                superior = source.get("paid_until")
                if type(superior) is not int or superior < renewed:
                    raise ValueError("Insufficient superior entitlement")
            target_update = {"paid_until":renewed}
        result = {**expected,**target_update,"created_at":now}
        if source_update is not None:
            tx.update(source_ref,source_update)
        tx.update(target_ref,target_update)
        tx.set(wallet_ref,{"available":available+amount,"reserved":reserved},merge=True)
        tx.create(ref("sim_sale_deposits",payment_id),{"seller":seller,"amount":amount,"environment":"simulation","created_at":now})
        tx.create(wallet_ref.collection("sale_entries").document(payment_id), {"seller_id":seller,"kind":"credit_sale" if kind == "credits" else "subscription_sale","amount":amount,"mode":"simulation","created_at":now})
        seller_notice = ref("sim_notification_inboxes",seller).collection("items").document("sale_"+payment_id)
        buyer_notice = ref("sim_notification_inboxes",buyer).collection("items").document("delivery_"+payment_id)
        tx.create(seller_notice, {"title":"Recebimento simulado confirmado","body":"Venda de créditos registrada na carteira simulada." if kind == "credits" else "Renovação registrada na carteira simulada.","category":"sales","environment":"simulation","created_at":now,"read":False})
        tx.create(buyer_notice, {"title":"Créditos recebidos (simulação)" if kind == "credits" else "Assinatura renovada (simulação)","body":f"Você recebeu {quantity} créditos simulados." if kind == "credits" else "Sua assinatura simulada recebeu mais 30 dias.","category":"credits" if kind == "credits" else "renewals","environment":"simulation","created_at":now,"read":False})
        tx.create(receipt,result)
        return {**result,"replayed":False}
    return apply(client.transaction())
