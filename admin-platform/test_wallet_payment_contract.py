import unittest
from dataclasses import replace
from unittest.mock import patch
from wallet_payment_provider import PayoutIntent, payment_provider, PaymentsDisabled
from wallet_payment_reconciliation import PayoutObservation, reconcile

class PaymentContractTests(unittest.TestCase):
    def setUp(self):
        self.intent = PayoutIntent("request-1","seller-1","destination-1",10000,300,9700)
        self.observation = PayoutObservation("provider-1","request-1","seller-1","destination-1",9700,"BRL","settled")

    def test_amount_validation(self):
        for changes in ({"gross_cents":True},{"net_cents":9701},{"fee_cents":-1},
                        {"fee_cents":100,"net_cents":9900},{"currency":"USD"},
                        {"verified_destination_ref":""}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(self.intent, **changes)

    def test_disabled_even_with_environment_flag(self):
        with patch.dict("os.environ", {"PAYMENTS_ENABLED":"true"}):
            provider = payment_provider()
            with self.assertRaises(PaymentsDisabled):
                provider.submit_payout(self.intent)
            with self.assertRaises(PaymentsDisabled):
                provider.lookup_payout("provider-1")

    def test_reconciliation_status(self):
        self.assertEqual(reconcile(self.intent,"provider-1",self.observation),"review_success")
        self.assertEqual(reconcile(self.intent,"provider-1",self.observation,"settled"),"no_change")
        failed = replace(self.observation,status="failed")
        self.assertEqual(reconcile(self.intent,"provider-1",failed),"review_failure")
        with self.assertRaises(ValueError):
            reconcile(self.intent,"provider-1",failed,"settled")

    def test_reconciliation_mismatches(self):
        for changes in ({"provider_reference":"other"},{"request_id":"other"},
                        {"seller_account_ref":"other"},{"destination_ref":"other"},
                        {"amount_cents":9701},{"amount_cents":9700.0},{"currency":"USD"},
                        {"status":"unknown"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                reconcile(self.intent,"provider-1",replace(self.observation,**changes))
        with self.assertRaises(ValueError):
            reconcile(self.intent,"",self.observation)
