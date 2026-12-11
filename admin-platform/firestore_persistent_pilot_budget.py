"""Persistent prepaid admission allowance for a private pilot.

An atomic reservation charges a whole block before local use. Unused units
are intentionally lost on restart. This is not a provider billing quota.
"""
import threading
from google.cloud import firestore

MAX_UNITS = 2000
BLOCK = 100

def reserve_block(client):
    doc = client.collection("system").document("private_pilot_budget_v1")
    @firestore.transactional
    def apply(tx):
        snap = doc.get(transaction=tx)
        data = snap.to_dict() if snap.exists else None
        # Must be explicitly initialized by the administrator, never auto reset.
        if not isinstance(data, dict) or data.get("enabled") is not True:
            return 0
        remaining = data.get("remaining")
        if type(remaining) is not int or not 0 <= remaining <= MAX_UNITS:
            return 0
        amount = min(BLOCK, remaining)
        if amount:
            tx.update(doc, {"remaining": remaining-amount})
        return amount
    return apply(client.transaction(max_attempts=2))

class PersistentPilotBudget:
    def __init__(self, allocate):
        self.allocate = allocate
        self.lock = threading.Lock()
        self.remaining = 0
        self.closed = False

    def reserve(self, cost):
        if type(cost) is not int or not 1 <= cost <= 20:
            raise ValueError("Invalid cost")
        with self.lock:
            if self.closed:
                return False
            if self.remaining < cost:
                try:
                    block = self.allocate()
                except Exception:
                    self.closed = True
                    return False
                if type(block) is not int or not cost <= block <= BLOCK:
                    self.closed = True
                    return False
                self.remaining = block
            self.remaining -= cost
            return True
