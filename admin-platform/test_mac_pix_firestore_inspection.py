"""Static safety regression tests for the Firestore read-only adapter."""
import ast
from pathlib import Path
import unittest


class FirestoreInspectionSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(__file__).with_name("mac_pix_firestore_inspection.py").read_text()
        cls.tree = ast.parse(cls.source)

    def test_no_mutation_calls(self):
        forbidden = {"create", "update", "set", "delete", "commit", "batch"}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                self.assertNotIn(node.func.attr, forbidden)

    def test_no_webhook_or_public_handler(self):
        functions = {n.name for n in ast.walk(self.tree)
                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.assertIn("inspect_mac_pix_transaction", functions)
        self.assertFalse({"webhook", "route", "fulfill_mac_pix_production"} & functions)

    def test_no_client_supplied_order_fields(self):
        self.assertIn('client.collection("private_asaas_mac_orders")', self.source)
        self.assertIn('client.collection("private_asaas_mac_payment_ids")', self.source)
        self.assertIn('client.collection("installations")', self.source)


if __name__ == "__main__":
    unittest.main()
