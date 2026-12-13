"""Offline regression tests for activation-ticket commercial eligibility.

Run: python -m unittest test_pro_activation_ticket_guards
No Firebase connection, Asaas request, or live license mutation.
"""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest

SOURCE = Path(__file__).with_name("firestore_devices.py")
NOW = 1800000000


class DeviceDenied(Exception):
    pass


class Document:
    def __init__(self, value):
        self.value = value

    def get(self, **_kwargs):
        return SimpleNamespace(to_dict=lambda: self.value)


class TicketGuards(unittest.TestCase):
    def setUp(self):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        function = next(
            n for n in tree.body
            if isinstance(n, ast.FunctionDef) and n.name == "_activation_quote_in_transaction"
        )
        scope = {
            "DeviceError": DeviceDenied,
            "MAC_LICENSE_PLANS": {3: (90, 500), 6: (180, 1000), 12: (365, 2000)},
            "APPS": {"original", "premium", "pro", "ultra_hd"},
            "re": __import__("re"),
        }
        # The function imports account_chain locally; mock that import by
        # temporarily supplying an in-memory firestore_auth module.
        import sys
        from unittest.mock import patch
        fake_auth = SimpleNamespace(account_chain=lambda *args: None)
        self.addCleanup(patch.stopall)
        patch.dict(sys.modules, {"firestore_auth": fake_auth}).start()
        scope["AuthError"] = type("AuthError", (Exception,), {})
        self.seller = "seller1"
        self.profile = {
            "enabled": True,
            "annual_price_cents": 2000,
            "public_id": "P" * 24,
        }
        self.index = {"seller_id": self.seller}
        def ref(_client, collection, _key):
            if collection == "seller_profiles":
                return Document(self.profile)
            if collection == "storefront_ids":
                return Document(self.index)
            raise AssertionError("Unexpected collection")
        scope["ref"] = ref
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"), scope)
        self.quote = scope["_activation_quote_in_transaction"]
        self.row = {
            "app": "pro", "mac": "02:AA:BB:CC:DD:EE",
            "owner_id": self.seller, "blocked": False,
            "license_kind": "trial",
        }

    def test_eligible_installation_can_quote(self):
        result = self.quote(None, None, self.row, NOW)
        self.assertEqual(result["amount_cents"], 2000)
        self.assertFalse(result["payment_available"])

    def test_missing_seller_is_denied(self):
        self.row.pop("owner_id")
        with self.assertRaisesRegex(DeviceDenied, "^Seller attribution missing$"):
            self.quote(None, None, self.row, NOW)

    def test_disabled_storefront_is_denied(self):
        self.profile["enabled"] = False
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_mismatched_storefront_index_is_denied(self):
        self.index["seller_id"] = "other"
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_blocked_installation_is_denied(self):
        self.row["blocked"] = True
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_founder_permanent_is_not_charged(self):
        self.row["license_kind"] = "founder_permanent"
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)


    def test_archived_installation_is_denied(self):
        self.row["archived_at"] = NOW
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_recovery_pending_is_denied(self):
        self.row["recovery_pending"] = True
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_invalid_storefront_public_id_is_denied(self):
        self.profile["public_id"] = "bad"
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_invalid_seller_price_is_denied(self):
        self.profile["annual_price_cents"] = 0
        with self.assertRaises(DeviceDenied):
            self.quote(None, None, self.row, NOW)

    def test_all_three_plans_have_expected_amounts(self):
        for months, amount in ((3, 500), (6, 1000), (12, 2000)):
            with self.subTest(months=months):
                self.assertEqual(self.quote(None, None, self.row, NOW, months)["amount_cents"], amount)

if __name__ == "__main__":
    unittest.main()
