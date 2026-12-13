"""Unit tests for transaction planning; no Firestore, Asaas, or real funds."""
import unittest
from mac_pix_transaction_plan import plan_mac_pix_transaction
from mac_pix_payment_validation import MacPaymentValidationError


class MacPixTransactionPlanTests(unittest.TestCase):
    def setUp(self):
        oid = "a" * 64
        iid = "b" * 32
        self.receipt = dict(environment="production", verified=True, order_id=oid,
                            payment_id="pay_123", seller_id="seller1",
                            installation_id=iid, amount_cents=2000)
        self.order = dict(order_id=oid, seller_id="seller1", installation_id=iid,
                          environment="production", status="bound", amount_cents=2000,
                          plan_months=12, duration_days=365, operation="activation",
                          app="pro", mac="AA:BB:CC", key_hash="key",
                          license_expires_at=100)
        self.binding = dict(self.order, payment_id="pay_123", app="pro",
                            mac="AA:BB:CC", key_hash="key", license_expires_at=100,
                            billing_type="PIX", currency="BRL",
                            external_reference="iveplay-mac-" + oid)
        self.device = dict(owner_id="seller1", app="pro", mac="AA:BB:CC",
                           key_hash="key", expires_at=100, license_kind="trial")
        self.index = {"order_id": oid}
        self.wallet = {"balance": 2}
        self.account = {"role": "master_revenda", "status": "active"}

    def plan(self, **overrides):
        args = dict(receipt=self.receipt, order=self.order, binding=self.binding,
                    device=self.device, payment_index=self.index, prior_event=None,
                    wallet=self.wallet, account=self.account, account_eligible=True, now=200)
        args.update(overrides)
        return plan_mac_pix_transaction(**args)

    def test_one_credit_and_expiry(self):
        result = self.plan()
        self.assertEqual(result["writes"]["wallet"]["balance"], 1)
        self.assertEqual(result["expires_at"], 200 + 365 * 86400)
        self.assertEqual(result["writes"]["event"]["payment_id"], "pay_123")
        self.assertEqual(result["writes"]["device"]["license_kind"], "paid")

    def test_paid_renewal_uses_existing_expiry(self):
        self.order["operation"] = "renewal"
        self.binding["operation"] = "renewal"
        self.device["license_kind"] = "paid"
        self.device["expires_at"] = 500
        self.binding["license_expires_at"] = 500
        self.order["license_expires_at"] = 500
        self.assertEqual(self.plan()["expires_at"], 500 + 365 * 86400)

    def test_unlimited_wallet_does_not_debit(self):
        self.account["role"] = "chef_master"
        self.wallet = {"balance": 0}
        self.assertEqual(self.plan()["writes"]["wallet"], {})

    def test_founder_with_no_wallet_can_activate(self):
        self.account["role"] = "super_admin"
        self.assertEqual(self.plan(wallet=None)["writes"]["wallet"], {})

    def test_master_with_unexpired_unlimited_term_can_activate(self):
        self.wallet = {"balance": 0, "unlimited_until": 201}
        self.assertEqual(self.plan()["writes"]["wallet"], {})
        self.wallet["unlimited_until"] = 200
        with self.assertRaises(MacPaymentValidationError):
            self.plan()

    def test_untrusted_wallet_unlimited_flag_does_not_bypass_credit_check(self):
        self.wallet = {"unlimited": True, "balance": 0}
        with self.assertRaises(MacPaymentValidationError):
            self.plan()

    def test_ultra_master_unlimited_requires_unexpired_term(self):
        self.account["role"] = "ultra_master"
        self.wallet = {"balance": 0, "unlimited_until": 201}
        self.assertEqual(self.plan()["writes"]["wallet"], {})
        self.wallet["unlimited_until"] = 200
        with self.assertRaises(MacPaymentValidationError):
            self.plan()

    def test_rejects_missing_credits_and_inactive_account(self):
        self.wallet["balance"] = 0
        with self.assertRaises(MacPaymentValidationError):
            self.plan()
        self.wallet["balance"] = 2
        with self.assertRaises(MacPaymentValidationError):
            self.plan(account_eligible=False)

    def test_rejects_replay_until_atomic_proof(self):
        event = dict(order_id=self.receipt["order_id"], payment_id="pay_123",
                     installation_id=self.receipt["installation_id"],
                     seller_id="seller1", plan_months=12, expires_at=1000)
        with self.assertRaises(MacPaymentValidationError):
            self.plan(prior_event=event)

    def test_rejects_stale_activation_operation(self):
        self.device["license_kind"] = "paid"
        with self.assertRaises(MacPaymentValidationError):
            self.plan()

    def test_rejects_device_or_order_changes(self):
        self.device["blocked"] = True
        with self.assertRaises(MacPaymentValidationError):
            self.plan()
        self.device["blocked"] = False
        self.order["amount_cents"] = 500
        with self.assertRaises(MacPaymentValidationError):
            self.plan()


if __name__ == "__main__":
    unittest.main()
