import unittest
from unittest.mock import Mock
from concurrent.futures import ThreadPoolExecutor
from firestore_persistent_pilot_budget import PersistentPilotBudget

class PersistentPilotBudgetTests(unittest.TestCase):
    def test_prepaid_blocks_across_restart(self):
        allocate = Mock(side_effect=[100,100,0])
        first = PersistentPilotBudget(allocate)
        self.assertTrue(first.reserve(20))
        second = PersistentPilotBudget(allocate)
        for _ in range(5):
            self.assertTrue(second.reserve(20))
        self.assertFalse(second.reserve(20))
        self.assertFalse(second.reserve(1))
        self.assertEqual(allocate.call_count,3)

    def test_concurrent(self):
        allocate=Mock(side_effect=[100,0])
        budget=PersistentPilotBudget(allocate)
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(lambda _:budget.reserve(2),range(100))),50)
        self.assertEqual(allocate.call_count,2)

    def test_fail_closed(self):
        allocate=Mock(side_effect=RuntimeError("unavailable"))
        budget=PersistentPilotBudget(allocate)
        self.assertFalse(budget.reserve(1))
        self.assertFalse(budget.reserve(1))
        allocate.assert_called_once()
