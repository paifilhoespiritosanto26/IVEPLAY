"""Pure unit tests for issue #15; no network, Firestore or Asaas credentials."""
import copy
import unittest
from decimal import Decimal
from mac_pix_payment_validation import validate_mac_pix_payment, MacPaymentValidationError


class MacPixPaymentValidationTests(unittest.TestCase):
    def setUp(self):
        self.order = {
            "order_id": "a" * 64, "installation_id": "b" * 32,
            "seller_id": "seller1", "payment_id": "pay_123",
            "customer_id": "cus_123", "environment": "sandbox",
            "billing_type": "PIX", "currency": "BRL", "status": "bound",
            "external_reference": "iveplay-mac-" + "a" * 64,
            "amount_cents": 2000,
        }
        self.payment = {
            "id": "pay_123", "status": "RECEIVED", "deleted": False,
            "externalReference": self.order["external_reference"],
            "customer": "cus_123", "billingType": "PIX", "value": Decimal("20.00"),
        }

    def test_valid_payment_returns_bound_identity(self):
        receipt = validate_mac_pix_payment(self.order, self.payment, environment="sandbox")
        self.assertEqual(receipt["installation_id"], "b" * 32)
        self.assertEqual(receipt["payment_id"], "pay_123")
        self.assertTrue(receipt["verified"])

    def test_rejects_mismatches(self):
        cases = [
            ("payment", "status", "PENDING"), ("payment", "deleted", True),
            ("payment", "id", "pay_wrong"), ("payment", "customer", "cus_other"),
            ("payment", "billingType", "BOLETO"),
            ("payment", "externalReference", "iveplay-mac-" + "c" * 64),
            ("payment", "value", Decimal("19.99")),
            ("payment", "value", Decimal("20.001")),
            ("payment", "value", 20.0),
            ("order", "seller_id", ""), ("order", "status", "fulfilled"),
            ("order", "amount_cents", True), ("order", "currency", "USD"),
            ("order", "environment", "production"),
        ]
        for target, key, value in cases:
            with self.subTest(target=target, key=key, value=value):
                order, payment = copy.deepcopy(self.order), copy.deepcopy(self.payment)
                (order if target == "order" else payment)[key] = value
                with self.assertRaises(MacPaymentValidationError):
                    validate_mac_pix_payment(order, payment, environment="sandbox")

    def test_order_mac_identity_must_be_checked_by_fulfillment(self):
        # Payment API cannot attest a device MAC; a valid trusted order for a
        # different installation still passes payment validation. The Firestore
        # transaction MUST check current device ownership and binding.
        other_order = copy.deepcopy(self.order)
        other_order["installation_id"] = "c" * 32
        receipt = validate_mac_pix_payment(other_order, self.payment, environment="sandbox")
        self.assertEqual(receipt["installation_id"], "c" * 32)

    def test_environment_must_match(self):
        with self.assertRaises(MacPaymentValidationError):
            validate_mac_pix_payment(self.order, self.payment, environment="production")


if __name__ == "__main__":
    unittest.main()
