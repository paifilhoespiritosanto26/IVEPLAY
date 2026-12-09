"""Simulation only. No bank calls, real funds, or public API routes."""
import re
import time
import hashlib
from google.cloud import firestore

FOUNDER = "founder"
MAX_CENTS = 100_000_000
def split_withdrawal(cents):
    if type(cents) is not int or not 1 <= cents <= MAX_CENTS:
        raise ValueError("Invalid withdrawal amount")
    fee = (cents * 3 + 50) // 100
    return cents - fee, fee

def _guard(client):
    import os
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
        raise RuntimeError("Wallet simulation requires disposable emulator")

def _key(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", value):
        raise ValueError("Invalid identifier")
    return value

def reserve_in_transaction(client, tx, seller, request_id, cents):
    _guard(client)
    seller, request_id = _key(seller), _key(request_id)
    net, fee = split_withdrawal(cents)
    if seller == FOUNDER:
        net, fee = cents, 0
    wallet = client.collection("sim_wallets").document(seller)
    operation = wallet.collection("withdrawals").document(request_id)
    old = operation.get(transaction=tx).to_dict()
    if old is not None:
        if old["gross"] != cents:
            raise ValueError("Conflicting request")
        return old
    row = wallet.get(transaction=tx).to_dict() or {}
    available, reserved = row.get("available", 0), row.get("reserved", 0)
    if any(type(v) is not int or v < 0 for v in (available, reserved)):
        raise ValueError("Invalid simulated wallet balance")
    if available < cents:
        raise ValueError("Insufficient simulated balance")
    result = dict(gross=cents, net=net, fee=fee, status="pending", created_at=int(time.time()))
    tx.update(wallet, dict(available=available-cents, reserved=reserved+cents))
    tx.create(operation, result)
    return result

def reserve(client, seller, request_id, cents):
    @firestore.transactional
    def apply(tx):
        return reserve_in_transaction(client, tx, seller, request_id, cents)
    return apply(client.transaction())

def settle(client, seller, request_id, success):
    _guard(client)
    seller, request_id = _key(seller), _key(request_id)
    if type(success) is not bool:
        raise ValueError("Invalid settlement")
    wallet = client.collection("sim_wallets").document(seller)
    founder = client.collection("sim_wallets").document(FOUNDER)
    operation = wallet.collection("withdrawals").document(request_id)
    target = "settled" if success else "failed"
    @firestore.transactional
    def apply(tx):
        row = operation.get(transaction=tx).to_dict()
        if not row:
            raise ValueError("Unknown withdrawal")
        if row["status"] == target:
            return row
        if row["status"] != "pending":
            raise ValueError("Conflicting settlement")
        balance = wallet.get(transaction=tx).to_dict()
        if not balance or any(type(balance.get(k)) is not int or balance[k] < 0 for k in ("available", "reserved")) or balance["reserved"] < row["gross"]:
            raise ValueError("Invalid reservation")
        owner = founder.get(transaction=tx).to_dict() or {}
        changes = dict(reserved=balance["reserved"]-row["gross"])
        if success and seller != FOUNDER:
            owner_available = owner.get("available", 0)
            if type(owner_available) is not int or owner_available < 0:
                raise ValueError("Invalid simulated founder balance")
            tx.set(founder, {"available":owner_available+row["fee"]}, merge=True)
            if row["fee"]:
                fee_id = hashlib.sha256((seller+":"+request_id).encode()).hexdigest()
                tx.create(founder.collection("fee_entries").document(fee_id),
                          {"amount":row["fee"], "created_at":int(time.time())})
        elif not success:
            changes["available"] = balance["available"]+row["gross"]
        tx.update(wallet, changes)
        tx.update(operation, {"status":target})
        return {**row,"status":target}
    return apply(client.transaction())

def credit_verified_simulated_sale(client, seller, payment_id, cents):
    """Emulator-only deposit, deduplicated globally by simulated payment ID."""
    _guard(client)
    seller, payment_id = _key(seller), _key(payment_id)
    if type(cents) is not int or not 1 <= cents <= MAX_CENTS:
        raise ValueError("Invalid simulated amount")
    wallet = client.collection("sim_wallets").document(seller)
    event = client.collection("sim_sale_deposits").document(payment_id)
    @firestore.transactional
    def apply(tx):
        previous = event.get(transaction=tx).to_dict()
        expected = {"seller":seller,"amount":cents,"environment":"simulation"}
        if previous is not None:
            if any(previous.get(k) != v for k,v in expected.items()):
                raise ValueError("Conflicting simulated payment")
            return {"credited":False,"replayed":True}
        row = wallet.get(transaction=tx).to_dict() or {}
        available = row.get("available",0)
        reserved = row.get("reserved",0)
        if type(available) is not int or type(reserved) is not int or available < 0 or reserved < 0:
            raise ValueError("Invalid simulated wallet")
        tx.set(wallet, {"available":available+cents,"reserved":reserved}, merge=True)
        tx.create(event,{**expected,"created_at":int(time.time())})
        return {"credited":True,"replayed":False}
    return apply(client.transaction())


def credit_fulfilled_mac_sandbox_order(client, order_id):
    """Deposit only a fulfilled MAC order's verified net into an emulator wallet.
    Retry-safe across interruptions. Never use for live balances or bank transfers.
    """
    _guard(client)
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    from firestore_devices import MAC_LICENSE_PLANS
    request_id=hashlib.sha256(("mac-sandbox:"+order_id).encode()).hexdigest()
    def ref(col,key):
        return client.collection(col).document(key)
    @firestore.transactional
    def apply(tx):
        order=ref("activation_checkout_orders",order_id).get(transaction=tx).to_dict() or {}
        binding=ref("private_asaas_mac_orders",order_id).get(transaction=tx).to_dict() or {}
        fulfillment=ref("credit_events",request_id).get(transaction=tx).to_dict() or {}
        payment_id=binding.get("payment_id")
        if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
            raise ValueError("Invalid payment")
        receipt=ref("private_asaas_mac_receipts",payment_id).get(transaction=tx).to_dict() or {}
        index=ref("private_asaas_mac_payment_ids",payment_id).get(transaction=tx).to_dict() or {}
        seller=_key(binding.get("seller_id"))
        installation=binding.get("installation_id")
        months=binding.get("plan_months")
        if type(months) is not int or months not in MAC_LICENSE_PLANS:
            raise ValueError("Invalid plan")
        days,amount=MAC_LICENSE_PLANS[months]
        expected={"seller_id":seller,"installation_id":installation,"plan_months":months,"duration_days":days}
        gross,net,fee=(receipt.get(k) for k in ("gross_cents","net_cents","provider_fee_cents"))
        if (not isinstance(installation,str) or not re.fullmatch(r"[a-f0-9]{32}",installation)
                or order.get("status")!="fulfilled_simulation" or order.get("fulfillment_id")!=request_id
                or order.get("access_granted") is not False or order.get("payment_available") is not False
                or binding.get("status")!="bound" or binding.get("environment")!="sandbox"
                or binding.get("billing_type")!="PIX" or binding.get("order_id")!=order_id
                or binding.get("external_reference")!="iveplay-mac-"+order_id
                or index.get("order_id")!=order_id or receipt.get("order_id")!=order_id
                or receipt.get("payment_id")!=payment_id or receipt.get("environment")!="sandbox"
                or receipt.get("access_granted") is not False or receipt.get("wallet_credited") is not False
                or any(row.get(k)!=v for row in (order,binding,receipt) for k,v in expected.items())
                or any(row.get("amount_cents")!=amount for row in (order,binding))
                or any(type(v) is not int or v<0 for v in (gross,net,fee))
                or gross!=amount or net+fee!=gross
                or fulfillment.get("sandbox_order_id")!=order_id or fulfillment.get("actor_id")!=seller
                or fulfillment.get("installation_id")!=installation or fulfillment.get("plan_months")!=months
                or fulfillment.get("duration_days")!=days or fulfillment.get("sale_cents")!=amount
                or fulfillment.get("action")!="activation" or fulfillment.get("quantity")!=1
                or type(fulfillment.get("expires_at")) is not int
                or fulfillment["expires_at"]!=order.get("simulated_expires_at")):
            raise ValueError("Invalid simulated MAC fulfillment")
        event=ref("sim_sale_deposits",payment_id)
        wallet=ref("sim_wallets",seller)
        previous=event.get(transaction=tx).to_dict()
        evidence={"seller":seller,"amount":net,"environment":"simulation",
                  "source":"mac_sandbox","order_id":order_id,"gross_cents":gross,"provider_fee_cents":fee}
        if previous is not None:
            if any(previous.get(k)!=v for k,v in evidence.items()):
                raise ValueError("Conflicting simulated payment")
            return {"credited":False,"replayed":True,"net_cents":net}
        row=wallet.get(transaction=tx).to_dict() or {}
        available,reserved=row.get("available",0),row.get("reserved",0)
        if any(type(v) is not int or v<0 for v in (available,reserved)):
            raise ValueError("Invalid simulated wallet")
        if net:
            tx.set(wallet,{"available":available+net,"reserved":reserved},merge=True)
        tx.create(event,{**evidence,"created_at":int(time.time())})
        return {"credited":bool(net),"replayed":False,"net_cents":net}
    return apply(client.transaction())


def complete_mac_sandbox_checkout(client, order_id):
    """Resume the simulated paid-order workflow without repeating either mutation.
    Only callable against a disposable emulator; no provider calls or public route.
    """
    _guard(client)
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    from firestore_activation import fulfill_mac_sandbox_order
    order_ref=client.collection("activation_checkout_orders").document(order_id)
    order=order_ref.get().to_dict() or {}
    if order.get("status")=="sandbox_charge_bound":
        fulfill_mac_sandbox_order(client,order_id)
    elif order.get("status")!="fulfilled_simulation":
        raise ValueError("Order not eligible for simulated fulfillment")
    # This transaction independently verifies the activation event and payment
    # evidence. If a prior attempt stopped after activation, resume here.
    deposit=credit_fulfilled_mac_sandbox_order(client,order_id)
    return {"status":"completed_simulation","order_id":order_id,
            "net_cents":deposit["net_cents"],"deposit_replayed":deposit["replayed"],
            "access_granted":False,"real_funds_moved":False}
