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
