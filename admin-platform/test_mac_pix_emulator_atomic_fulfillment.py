"""Safety regression checks for emulator-only atomic fulfillment."""
import ast
from pathlib import Path
import unittest


class EmulatorAtomicFulfillmentSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(__file__).with_name(
            "mac_pix_emulator_atomic_fulfillment.py").read_text()
        cls.tree = ast.parse(cls.source)

    def test_emulator_guard_runs_before_transaction(self):
        fn = next(node for node in self.tree.body
                  if isinstance(node, ast.FunctionDef)
                  and node.name == "fulfill_mac_pix_emulator_only")
        self.assertIsInstance(fn.body[0], ast.Expr)
        self.assertIsInstance(fn.body[0].value, ast.Call)
        self.assertEqual(fn.body[0].value.func.id, "_guard")

    def test_atomic_transaction_contains_reads_before_writes(self):
        self.assertIn("@firestore.transactional", self.source)
        self.assertIn("ref.get(transaction=tx)", self.source)
        self.assertIn('tx.create(refs["event"]', self.source)
        self.assertIn('tx.update(refs["wallet"]', self.source)
        self.assertIn('tx.update(refs["device"]', self.source)

    def test_replay_rejected_before_debit(self):
        replay = self.source.index('if rows["event"] is not None:')
        debit = self.source.index('tx.update(refs["wallet"]')
        self.assertLess(replay, debit)
        self.assertIn("Payment already fulfilled; no second debit", self.source)

    def test_no_public_endpoint_or_live_api(self):
        self.assertNotIn("@app.route", self.source)
        self.assertNotIn("api.asaas.com", self.source)
        self.assertNotIn("production_fire", self.source)


if __name__ == "__main__":
    unittest.main()
