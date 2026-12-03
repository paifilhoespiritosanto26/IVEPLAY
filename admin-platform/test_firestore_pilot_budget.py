import unittest
from concurrent.futures import ThreadPoolExecutor
from firestore_pilot_budget import PilotBudget

class PilotBudgetTests(unittest.TestCase):
    def test_minute_and_lifetime(self):
        now=[0]
        b=PilotBudget(lambda:now[0])
        for _ in range(60):
            self.assertTrue(b.reserve())
        self.assertFalse(b.reserve())
        for minute in range(1,34):
            now[0]=minute*60
            for _ in range(min(60,2000-b.used)):
                self.assertTrue(b.reserve())
        self.assertEqual(b.used,2000)
        now[0]+=60
        self.assertFalse(b.reserve())

    def test_concurrent(self):
        b=PilotBudget(lambda:0)
        with ThreadPoolExecutor(max_workers=8) as pool:
            self.assertEqual(sum(pool.map(lambda _: b.reserve(2),range(100))),30)

    def test_invalid(self):
        b=PilotBudget(lambda:0)
        for cost in (0,-1,True,21):
            with self.assertRaises(ValueError):
                b.reserve(cost)
