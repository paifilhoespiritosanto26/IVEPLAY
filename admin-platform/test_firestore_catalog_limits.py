import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from google.cloud import firestore
from firestore_catalog_limits import CatalogLimits


class LimitTest(unittest.TestCase):
    def test_transient_storage_error_does_not_close_worker(self):
        now = [300]
        limits = CatalogLimits(None, lambda: now[0])
        with patch("firestore_catalog_limits._allocate", side_effect=[RuntimeError(), 12]) as allocate:
            self.assertEqual(limits.reserve("status", 2, "a"), (503, 5))
            now[0] += 2
            self.assertEqual(limits.reserve("status", 2, "a"), (503, 3))
            now[0] += 3
            self.assertEqual(limits.reserve("status", 2, "a"), (0, 0))
            self.assertEqual(allocate.call_count, 2)


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Local Firestore only")
class HostedBudgetTest(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-cap-" + uuid.uuid4().hex[:10])
        self.addCleanup(self.db.close)
        self.control = self.db.collection("system").document("private_pilot_budget_v1")
        self.control.set(dict(enabled=True, remaining=0))
        self.now = 600
        self.worker = self.new_worker()

    def new_worker(self):
        return CatalogLimits(self.db, lambda: self.now)

    def test_one_installation_cannot_consume_whole_quota(self):
        for i in range(18):
            self.assertEqual(self.worker.reserve("status", 2, "a"), (0, 0))
        self.assertEqual(self.worker.reserve("status", 2, "a"), (429, 60))
        self.assertEqual(self.worker.reserve("status", 2, "b"), (0, 0))
        self.now += 60
        self.assertEqual(self.worker.reserve("status", 2, "a"), (0, 0))

    def test_bounded_across_restart_and_recovery_without_refilling_pilot(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda i: self.worker.reserve("status", 2, str(i)), range(72)))
        self.assertEqual(results.count((0, 0)), 60)
        other = self.new_worker()
        self.now += 56
        self.assertEqual(other.reserve("status", 2, "b"), (429, 4))
        for op, cost in (("activation_ticket", 10), ("register", 12), ("offer", 6)):
            self.assertEqual(other.reserve(op, cost), (0, 0))
        self.now += 4
        self.assertEqual(other.reserve("status", 2, "b"), (0, 0))
        self.assertEqual(self.control.get().to_dict(), dict(enabled=True, remaining=0))

    def test_polling_longer_than_legacy_allowance(self):
        for i in range(1002):
            self.now += 5
            self.assertEqual(self.worker.reserve("status", 2, "a"), (0, 0))
        self.assertEqual(self.worker.reserve("status", 2, "b"), (0, 0))
        self.assertEqual(self.control.get().to_dict()["remaining"], 0)

    def test_invalid_control_fails_closed(self):
        for bad in (dict(enabled=False, remaining=100),dict(enabled=True,remaining=-1),
                    dict(enabled=True,remaining=True),dict(enabled=True,remaining=2001)):
            self.control.set(bad)
            self.assertEqual(self.new_worker().reserve("status", 2, "a")[0], 503)
        self.control.delete()
        self.assertEqual(self.new_worker().reserve("register", 12)[0], 503)
