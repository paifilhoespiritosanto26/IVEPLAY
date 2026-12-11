"""Process-local admission budget for a single-worker private pilot.

This is supplementary protection, not a distributed or persistent quota.
A restart resets the counters. Never use alone for a public production API.
"""
import threading
import time

class PilotBudget:
    def __init__(self, clock=time.monotonic):
        self.clock=clock
        self.lock=threading.Lock()
        self.started=clock()
        self.used=0
        self.minute=int(self.started//60)
        self.minute_used=0

    def reserve(self, cost=1):
        if type(cost) is not int or not 1 <= cost <= 20:
            raise ValueError("Invalid admission cost")
        with self.lock:
            now=self.clock()
            minute=int(now//60)
            if minute != self.minute:
                self.minute=minute
                self.minute_used=0
            # Conservative per-process lifetime allowance, no automatic daily reset.
            if self.used+cost>2000 or self.minute_used+cost>60:
                return False
            self.used+=cost
            self.minute_used+=cost
            return True
