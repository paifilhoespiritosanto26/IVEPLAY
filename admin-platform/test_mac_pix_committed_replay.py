"""No-service tests for committed payment replay verification."""
import copy
import unittest
from mac_pix_committed_replay import verify_committed_mac_fulfillment
from mac_pix_payment_validation import MacPaymentValidationError


class CommittedReplayTests(unittest.TestCase):
    def setUp(self):
        self.receipt = dict(verified=True, environment="production",
                            order_id="a"*64, payment_id="pay_1",
                            seller_id="seller", installation_id="b"*32,
                            amount_cents=2000)
        self.order = dict(order_id="a"*64, status="fulfilled",
                          fulfillment_id="pay_1", environment="production",
                          seller_id="seller", installation_id="b"*32,
                          plan_months=12, amount_cents=2000)
        self.binding = dict(order_id="a"*64, payment_id="pay_1",
                            environment="production", seller_id="seller",
                            installation_id="b"*32, plan_months=12, amount_cents=2000,
                            app="pro", mac="AA:BB:CC", key_hash="key")
        self.device = dict(owner_id="seller", license_kind="paid", expires_at=500,
                           app="pro", mac="AA:BB:CC", key_hash="key")
        self.payment_index = dict(order_id="a"*64)
        self.event = dict(order_id="a"*64, payment_id="pay_1",
                          seller_id="seller", installation_id="b"*32,
                          plan_months=12, amount_cents=2000, expires_at=400)

    def verify(self):
        return verify_committed_mac_fulfillment(
            receipt=self.receipt, order=self.order, binding=self.binding,
            device=self.device, payment_index=self.payment_index,
            event=self.event)

    def test_valid_replay_does_not_write(self):
        result = self.verify()
        self.assertTrue(result["replayed"])
        self.assertEqual(result["writes"], {})
        self.assertEqual(result["expires_at"], 400)

    def test_conflicts_rejected(self):
        for attr, key, value in [
            ("receipt", "verified", False),
            ("receipt", "amount_cents", 500),
            ("order", "status", "bound"),
            ("order", "fulfillment_id", "pay_other"),
            ("binding", "payment_id", "pay_other"),
            ("binding", "seller_id", "other"),
            ("binding", "amount_cents", 500),
            ("device", "mac", "OTHER"),
            ("device", "owner_id", "other"),
            ("device", "expires_at", 399),
            ("payment_index", "order_id", "other"),
            ("event", "installation_id", "c"*32),
            ("event", "expires_at", True),
        ]:
            with self.subTest(attr=attr, key=key):
                row = getattr(self, attr)
                previous = row[key]
                row[key] = value
                with self.assertRaises(MacPaymentValidationError):
                    self.verify()
                row[key] = previous


if __name__ == "__main__":
    unittest.main()
