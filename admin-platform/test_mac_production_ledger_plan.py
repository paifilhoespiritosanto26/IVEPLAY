import unittest
from mac_license_transition_preflight import MacTransitionError
from mac_production_ledger_plan import plan_production_mac_ledger
from test_mac_license_transition_preflight import FulfillmentPlanningTests


class ProductionLedgerTests(unittest.TestCase):
    def setUp(self):
        fixture = FulfillmentPlanningTests("test_combined_records")
        fixture.setUp()
        self.fixture = fixture
        self.wallet = dict(seller_id="seller", environment="production",
                           currency="BRL", available_cents=1000,
                           reserved_cents=300, revision=4)

    def plan(self, prior=None):
        f = self.fixture
        return plan_production_mac_ledger(*f.rows, f.device, f.account,
                                          f.credits, f.pending, self.wallet,
                                          prior, f.now)

    def test_net_deposit_and_no_withdrawal_fee(self):
        result = self.plan()
        self.assertEqual(result["seller_wallet_update"],
                         {"available_cents": 2900, "revision": 5})
        self.assertEqual(result["expected_wallet_revision"], 4)
        self.assertEqual(result["deposit"]["amount_cents"], 1900)
        self.assertEqual(result["deposit"]["provider_fee_cents"], 100)
        self.assertEqual(result["deposit"]["fulfillment_id"], result["request_id"])
        self.assertEqual(result["credit_wallet_update"], {"balance": 2})
        self.assertEqual(self.wallet["available_cents"], 1000)
        self.assertEqual(self.wallet["reserved_cents"], 300)

    def test_reject_any_existing_deposit(self):
        for prior in ({}, self.plan()["deposit"], {"seller_id": "other"}):
            with self.subTest(prior=prior), self.assertRaises(MacTransitionError):
                self.plan(prior)

    def test_reject_invalid_wallet(self):
        for key, value in (("seller_id", "other"), ("environment", "sandbox"),
                           ("currency", "USD"), ("available_cents", -1),
                           ("reserved_cents", True), ("revision", 1.5)):
            with self.subTest(key=key):
                original = self.wallet[key]
                self.wallet[key] = value
                try:
                    with self.assertRaises(MacTransitionError):
                        self.plan()
                finally:
                    self.wallet[key] = original

    def test_sandbox_receipt_cannot_create_production_deposit(self):
        self.fixture.rows[2]["environment"] = "sandbox"
        with self.assertRaises(MacTransitionError):
            self.plan()
