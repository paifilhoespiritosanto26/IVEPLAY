"""Pure tests for MAC PIX fulfillment preflight; no external services."""
import copy
import unittest
from mac_pix_fulfillment_preflight import plan_mac_fulfillment
from mac_pix_payment_validation import MacPaymentValidationError


class FulfillmentPreflightTests(unittest.TestCase):
    def setUp(self):
        self.receipt = {"environment": "production", "verified": True,
                        "order_id": "a"*64, "payment_id": "pay_1",
                        "seller_id": "seller1", "installation_id": "b"*32,
                        "amount_cents": 2000}
        self.order = {"order_id": "a"*64, "seller_id": "seller1",
                      "installation_id": "b"*32, "environment": "production",
                      "status": "bound", "amount_cents": 2000,
                      "plan_months": 12, "duration_days": 365,
                      "app": "pro", "mac": "AA:BB:CC", "key_hash": "key",
                        "billing_type": "PIX", "currency": "BRL",
                        "external_reference": "iveplay-mac-" + "a"*64,
                      "license_expires_at": 100, "operation": "activation"}
        self.binding = {**self.order, "payment_id": "pay_1", "app": "pro",
                        "mac": "AA:BB:CC", "key_hash": "key",
                        "license_expires_at": 100}
        self.device = {"owner_id": "seller1", "app": "pro", "mac": "AA:BB:CC",
                       "key_hash": "key", "expires_at": 100,
                       "license_kind": "trial"}
        self.index = {"order_id": "a"*64}

    def check(self, prior_event=None):
        return plan_mac_fulfillment(receipt=self.receipt, order=self.order,
                                    binding=self.binding, device=self.device,
                                    payment_index=self.index, prior_event=prior_event)

    def test_eligible(self):
        self.assertEqual(self.check()["duration_days"], 365)

    def test_replay_requires_matching_identity(self):
        prior = {"order_id": "a"*64, "payment_id": "pay_1",
                 "installation_id": "b"*32, "seller_id": "seller1",
                 "plan_months": 12}
        self.assertTrue(self.check(prior)["replayed"])
        prior["payment_id"] = "pay_other"
        with self.assertRaises(MacPaymentValidationError):
            self.check(prior)

    def test_paid_license_requires_renewal_operation(self):
        self.device["license_kind"] = "paid"
        self.order["operation"] = "renewal"
        self.binding["operation"] = "renewal"
        self.assertEqual(self.check()["duration_days"], 365)

    def test_paid_license_rejects_activation_operation(self):
        self.device["license_kind"] = "paid"
        with self.assertRaises(MacPaymentValidationError):
            self.check()

    def test_trial_license_rejects_renewal_operation(self):
        self.order["operation"] = "renewal"
        self.binding["operation"] = "renewal"
        with self.assertRaises(MacPaymentValidationError):
            self.check()

    def test_fail_closed(self):
        changes = [
            (self.receipt, "verified", False),
            (self.receipt, "environment", "sandbox"),
            (self.order, "amount_cents", 500),
            (self.order, "plan_months", 3),
            (self.binding, "payment_id", "pay_wrong"),
            (self.binding, "billing_type", "BOLETO"),
            (self.binding, "external_reference", "wrong"),
            (self.order, "mac", "wrong"),
            (self.binding, "seller_id", "other"),
            (self.device, "owner_id", "other"),
            (self.device, "expires_at", 200),
            (self.device, "blocked", True),
            (self.device, "license_kind", "founder_permanent"),
            (self.index, "order_id", "other"),
        ]
        for obj, key, new in changes:
            old = obj.get(key)
            had = key in obj
            with self.subTest(key=key, new=new):
                obj[key] = new
                with self.assertRaises(MacPaymentValidationError):
                    self.check()
                if had:
                    obj[key] = old
                else:
                    del obj[key]


if __name__ == "__main__":
    unittest.main()
