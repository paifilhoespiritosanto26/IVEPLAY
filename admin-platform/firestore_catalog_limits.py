"""Rate limits for the hosted multi-app catalog. No license or wallet writes.

Unlike the single-installation pilot, regular polling never consumes a
lifetime entitlement. Workers prepay small blocks in fixed UTC minutes.
A restart discards unused units. Counters are bounded to one doc per lane.
"""
import logging
import threading
import time
from google.cloud import firestore
from firestore_persistent_pilot_budget import MAX_UNITS

log = logging.getLogger(__name__)
# Units use the existing endpoint costs. Separate reads from enrollment
# and the checkout so a polling client cannot starve other operations.
_LANES = {"status": (120, 12), "offer": (60, 12),
          "register": (60, 12), "checkout": (60, 20)}
ROUTES = {"status": "status", "offer": "offer", "register": "register",
          "activation_quote": "checkout", "activation_ticket": "checkout",
          "activation_ticket_redeem": "checkout"}


class BudgetUnavailable(Exception):
    pass


def _allocate(client, lane, minute, cost):
    capacity, size = _LANES[lane]
    control = client.collection("system").document("private_pilot_budget_v1")
    counter = client.collection("device_request_limits").document("catalog_minute_" + lane)

    @firestore.transactional
    def apply(tx):
        flags = control.get(transaction=tx, timeout=3, retry=None).to_dict()
        # Retain the operator's emergency stop, independent of legacy units.
        from panel_registry import customer_service
        if not isinstance(flags, dict) or flags.get("enabled") is not True:
            raise BudgetUnavailable()
        if not customer_service() and (type(flags.get("remaining")) is not int
                or not 0 <= flags["remaining"] <= MAX_UNITS):
            raise BudgetUnavailable()
        snap = counter.get(transaction=tx, timeout=3, retry=None)
        used = 0
        if snap.exists:
            row = snap.to_dict()
            if (type(row.get("minute")) is not int or row["minute"] > minute
                    or type(row.get("used")) is not int or not 0 <= row["used"] <= capacity):
                raise BudgetUnavailable()
            if row["minute"] == minute:
                used = row["used"]
        amount = min(size, capacity - used)
        if amount < cost:
            return 0
        tx.set(counter, {"minute": minute, "used": used + amount})
        return amount

    return apply(client.transaction(max_attempts=2))


class CatalogLimits:
    def __init__(self, client, clock=time.time):
        self.client = client
        self.clock = clock
        self.lock = threading.Lock()
        self.lanes = {}

    def reserve(self, endpoint, cost, ident=None):
        """Return (HTTP error or 0, retry seconds). Storage failure is transient."""
        lane = ROUTES[endpoint]
        if type(cost) is not int or not 1 <= cost <= _LANES[lane][1]:
            raise ValueError("Invalid catalog cost")
        with self.lock:
            now = int(self.clock())
            minute, elapsed = divmod(now, 60)
            state = self.lanes.get(lane)
            if state is None or state["minute"] != minute:
                state = dict(minute=minute, left=0, spent=False, devices={}, retry_at=0)
                self.lanes[lane] = state
            if state["retry_at"] > now:
                return 503, state["retry_at"] - now
            if lane == "status" and state["devices"].get(ident, 0) >= 18:
                return 429, 60 - elapsed
            if state["left"] < cost:
                if state["spent"]:
                    return 429, 60 - elapsed
                try:
                    amount = _allocate(self.client, lane, minute, cost)
                except Exception as exc:
                    log.warning("catalog capacity unavailable lane=%s type=%s",
                                lane, type(exc).__name__)
                    state["retry_at"] = now + 5
                    return 503, 5
                if amount == 0:
                    state["spent"] = True
                    return 429, 60 - elapsed
                state["left"] += amount
            state["left"] -= cost
            if lane == "status":
                state["devices"][ident] = state["devices"].get(ident, 0) + 1
            return 0, 0
