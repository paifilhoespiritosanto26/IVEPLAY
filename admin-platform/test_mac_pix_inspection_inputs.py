"""Tests for inspection input guards without contacting Firestore."""
import os
import sys
import types
import unittest
from unittest.mock import patch

# CI runs pure input guards without installing the Firestore SDK.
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
from mac_pix_firestore_inspection import inspect_mac_pix_transaction
from mac_pix_payment_validation import MacPaymentValidationError


class InspectionInputTests(unittest.TestCase):
    def setUp(self):
        self.receipt = dict(environment="production", verified=True,
                            order_id="a"*64, payment_id="pay_123",
                            installation_id="b"*32, seller_id="seller")

    def inspect(self):
        return inspect_mac_pix_transaction(
            None, receipt=self.receipt, account_eligible=True, now=100)

    def test_sandbox_configuration_denied(self):
        with patch.dict(os.environ, {"ASAAS_ENVIRONMENT": "sandbox"}):
            with self.assertRaisesRegex(MacPaymentValidationError, "configuration"):
                self.inspect()

    def test_missing_verification_denied(self):
        self.receipt["verified"] = False
        with patch.dict(os.environ, {"ASAAS_ENVIRONMENT": "production"}):
            with self.assertRaisesRegex(MacPaymentValidationError, "receipt"):
                self.inspect()

    def test_malformed_identifiers_denied_before_firestore(self):
        for key, value in (("order_id", "../orders"), ("payment_id", "not-a-payment"),
                           ("installation_id", "bad"), ("seller_id", "")):
            with self.subTest(key=key):
                old = self.receipt[key]
                self.receipt[key] = value
                with patch.dict(os.environ, {"ASAAS_ENVIRONMENT": "production"}):
                    with self.assertRaisesRegex(MacPaymentValidationError, "identity"):
                        self.inspect()
                self.receipt[key] = old


if __name__ == "__main__":
    unittest.main()
