"""Read-only reconciliation unit tests with injected dependencies."""
import sys
import types
import unittest
from unittest.mock import patch

# Standalone CI has no Firestore SDK; only dependency wiring is tested here.
if "google.cloud.firestore" not in sys.modules:
    google = types.ModuleType("google")
    google.__path__ = []
    cloud = types.ModuleType("google.cloud")
    cloud.__path__ = []
    firestore = types.ModuleType("google.cloud.firestore")
    firestore.transactional = lambda fn: fn
    sys.modules.setdefault("google", google)
    sys.modules.setdefault("google.cloud", cloud)
    sys.modules.setdefault("google.cloud.firestore", firestore)
from mac_pix_readonly_reconciliation import inspect_verified_mac_pix_order
from mac_pix_payment_validation import MacPaymentValidationError

OID = "a" * 64


class Snapshot:
    def __init__(self, value):
        self.value = value
    def to_dict(self):
        return self.value


class Document:
    def __init__(self, value):
        self.value = value
    def get(self):
        return Snapshot(self.value)


class Collection:
    def __init__(self, value):
        self.value = value
    def document(self, key):
        assert key == OID
        return Document(self.value)


class Client:
    def __init__(self, order):
        self.order = order
    def collection(self, name):
        assert name == "activation_checkout_orders"
        return Collection(self.order)


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.order = {"order_id": OID, "environment": "production", "status": "bound"}
        self.receipt = {"order_id": OID, "verified": True, "environment": "production"}

    def test_calls_provider_then_inspection(self):
        with patch("mac_pix_readonly_reconciliation.fetch_verified_production_mac_payment",
                   return_value=self.receipt) as provider, patch(
                   "mac_pix_readonly_reconciliation.inspect_mac_pix_transaction",
                   return_value={"writes": {}, "replayed": True}) as inspect:
            result = inspect_verified_mac_pix_order(Client(self.order), OID,
                                                     account_eligible=True, now=123)
            self.assertTrue(result["replayed"])
            provider.assert_called_once_with(self.order)
            inspect.assert_called_once()

    def test_rejects_bad_order_without_provider_call(self):
        for order in (None, {"order_id": OID, "environment": "sandbox", "status": "bound"},
                      {"order_id": OID, "environment": "production", "status": "pending"}):
            with self.subTest(order=order), patch(
                    "mac_pix_readonly_reconciliation.fetch_verified_production_mac_payment") as provider:
                with self.assertRaises(MacPaymentValidationError):
                    inspect_verified_mac_pix_order(Client(order), OID,
                                                   account_eligible=True, now=123)
                provider.assert_not_called()

    def test_rejects_untrusted_identity(self):
        with patch("mac_pix_readonly_reconciliation.fetch_verified_production_mac_payment",
                   return_value={"order_id": "b"*64}):
            with self.assertRaises(MacPaymentValidationError):
                inspect_verified_mac_pix_order(Client(self.order), OID,
                                               account_eligible=True, now=123)


if __name__ == "__main__":
    unittest.main()
