import os
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
from google.cloud import firestore
from pilot_quota_migration import _replenish, RECEIPT, run_once


class ScopeTests(unittest.TestCase):
    def test_skip_other_services(self):
        db = Mock()
        with patch.dict(os.environ, {}, clear=True):
            run_once(db)
        self.assertFalse(db.mock_calls)


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "Local emulator only")
class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-once-" + uuid.uuid4().hex[:10])
        self.addCleanup(self.db.close)
        system = self.db.collection("system")
        self.guard = system.document("homologation_guard")
        self.guard.set(dict(purpose="iveplay-homologation", project="iveplay",
                            database="(default)", synthetic_data_only=True))
        self.receipt = system.document(RECEIPT)
        self.budget = system.document("private_pilot_budget_v1")
        self.budget.set({"enabled":True,"remaining":0,"untouched":42})

    def test_only_once_even_when_spent_again(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(_replenish, [self.db, self.db]))
        self.assertCountEqual(results, ["applied","already_applied"])
        self.assertEqual(self.budget.get().to_dict(),dict(enabled=True,remaining=2000,untouched=42))
        self.assertEqual(self.receipt.get().to_dict()["added"], 2000)
        self.budget.update({"remaining":0})
        self.assertEqual(_replenish(self.db), "already_applied")
        self.assertEqual(self.budget.get().to_dict()["remaining"], 0)

    def test_invalid_state_does_not_write(self):
        for sample in [dict(enabled=False,remaining=0),dict(enabled=True,remaining=False),
                       dict(enabled=True,remaining=2),dict(enabled=True,remaining=-1)]:
            self.budget.set(sample)
            self.assertEqual(_replenish(self.db),"not_empty_or_disabled")
            self.assertEqual(self.budget.get().to_dict(), sample)
        self.guard.delete()
        self.budget.set(dict(enabled=True,remaining=0))
        self.assertEqual(_replenish(self.db),"guard_refused")
        self.assertFalse(self.receipt.get().exists)
