import unittest
from decimal import Decimal
from unittest.mock import patch
from asaas_payment_reconciliation import verify_received


class CheckoutBillingTypeTests(unittest.TestCase):
    def test_pix_requires_verified_order_and_method(self):
        expected = dict(expected_reference="order-test", expected_customer="cus_test",
                        expected_cents=500, expected_billing_type="PIX")
        payment = dict(id="pay_test", status="RECEIVED", deleted=False,
                       externalReference="order-test", customer="cus_test",
                       value=Decimal("5.00"), billingType="PIX")
        with patch("asaas_payment_reconciliation.retrieve_payment", return_value=payment):
            self.assertTrue(verify_received("pay_test", **expected))
        for change in ({"billingType":"BOLETO"}, {"billingType":None},
                       {"status":"PENDING"}, {"value":Decimal("4.99")},
                       {"customer":"cus_other"}, {"externalReference":"other-order"},
                       {"deleted":True}):
            with self.subTest(change=change), patch("asaas_payment_reconciliation.retrieve_payment", return_value={**payment, **change}):
                self.assertFalse(verify_received("pay_test", **expected))

    def test_invalid_method_rejected_before_provider_lookup(self):
        with patch("asaas_payment_reconciliation.retrieve_payment") as lookup:
            with self.assertRaises(ValueError):
                verify_received("pay_test", expected_reference="order-test",
                                expected_customer="cus_test", expected_cents=500,
                                expected_billing_type="OTHER")
            lookup.assert_not_called()
