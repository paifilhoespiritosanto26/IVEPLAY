"""Offline tests: no Asaas calls, Firestore writes, or charges."""
from unittest.mock import patch
import unittest

from mac_payment_fulfillment_guard import validate_mac_payment, MacFulfillmentError


def fixtures():
    ident = "a" * 32
    order = "b" * 64
    binding = dict(order_id=order, environment="sandbox", billing_type="PIX", currency="BRL",
                   payment_id="pay_test123", customer_id="cus_test123",
                   external_reference="iveplay-mac-" + order,
                   seller_id="seller_1", installation_id=ident,
                   key_hash="secret_hash", mac="02:00:00:00:00:01", app="pro",
                   license_expires_at=None, plan_months=12,
                   duration_days=365, amount_cents=2000)
    device = dict(id=ident, owner_id="seller_1", key_hash="secret_hash",
                  mac=binding["mac"], app="pro", expires_at=None,
                  blocked=False, retired=False, archived_at=None,
                  license_kind="trial")
    payment = dict(id=binding["payment_id"], status="RECEIVED", deleted=False,
                   billingType="PIX", customer=binding["customer_id"],
                   externalReference=binding["external_reference"], value=20)
    return payment, binding, device


class FulfillmentGuardTests(unittest.TestCase):
    def setUp(self):
        self._mock = patch.dict('sys.modules', {'firestore_devices': __import__('types').SimpleNamespace(
            MAC_LICENSE_PLANS={3: (90, 500), 6: (180, 1000), 12: (365, 2000)})})
        self._mock.start()
        self.addCleanup(self._mock.stop)

    def test_valid_payment(self):
        p, b, d = fixtures()
        result = validate_mac_payment(p, b, d)
        self.assertEqual(result["installation_id"], d["id"])
        self.assertEqual(result["amount_cents"], 2000)

    def test_all_offered_plans(self):
        for months, days, cents in ((3, 90, 500), (6, 180, 1000), (12, 365, 2000)):
            with self.subTest(months=months):
                p, b, d = fixtures()
                b.update(plan_months=months, duration_days=days, amount_cents=cents)
                p["value"] = cents // 100
                self.assertEqual(validate_mac_payment(p, b, d)["duration_days"], days)

    def test_reject_order_reference_mismatch(self):
        p, b, d = fixtures()
        b["order_id"] = "c" * 64
        with self.assertRaises(MacFulfillmentError):
            validate_mac_payment(p, b, d)

    def test_reject_payment_mismatch(self):
        for field, value in (("status", "PENDING"), ("deleted", True),
                             ("billingType", "BOLETO"), ("customer", "cus_other"),
                             ("externalReference", "wrong"), ("value", 5)):
            with self.subTest(field=field):
                p, b, d = fixtures()
                p[field] = value
                with self.assertRaises(MacFulfillmentError):
                    validate_mac_payment(p, b, d)

    def test_reject_device_mismatch(self):
        for field, value in (("owner_id", "other"), ("key_hash", "other"),
                             ("blocked", True), ("recovery_pending", True),
                             ("license_kind", "founder_permanent"),
                             ("mac", "02:00:00:00:00:02")):
            with self.subTest(field=field):
                p, b, d = fixtures()
                d[field] = value
                with self.assertRaises(MacFulfillmentError):
                    validate_mac_payment(p, b, d)

    def test_reject_invalid_binding(self):
        for field, value in (("customer_id", None), ("external_reference", None),
                             ("payment_id", "wrong"), ("plan_months", 7),
                             ("amount_cents", 1000), ("environment", "unknown")):
            with self.subTest(field=field):
                p, b, d = fixtures()
                b[field] = value
                with self.assertRaises(MacFulfillmentError):
                    validate_mac_payment(p, b, d)


if __name__ == "__main__":
    unittest.main()
