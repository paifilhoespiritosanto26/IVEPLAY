"""Asaas-to-emulator fulfillment tests with a mocked provider."""
import unittest
import os
import sys
import types

if 'google.cloud.firestore' not in sys.modules:
    google = types.ModuleType('google')
    google.__path__ = []
    cloud = types.ModuleType('google.cloud')
    cloud.__path__ = []
    firestore = types.ModuleType('google.cloud.firestore')
    firestore.transactional = lambda fn: fn
    sys.modules.setdefault('google', google)
    sys.modules.setdefault('google.cloud', cloud)
    sys.modules.setdefault('google.cloud.firestore', firestore)
from unittest.mock import patch

from mac_pix_payment_validation import MacPaymentValidationError
from mac_pix_emulator_reconciliation import reconcile_and_fulfill_emulator_only
from test_mac_pix_atomic_execution import Client, OID, IID, PID


class ReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.client.data[("activation_checkout_orders", OID)]["payment_id"] = PID
        self.client.data[("private_asaas_mac_orders", OID)]["customer_id"] = "cus_test123"
        self.client.data[("accounts", "seller1")] = {"role": "master_revenda", "status": "active", "blocked": False}
        self.receipt = dict(environment="production", verified=True,
                            order_id=OID, payment_id=PID, seller_id="seller1",
                            installation_id=IID, amount_cents=2000)

    def test_missing_private_binding_never_calls_provider(self):
        self.client.data.pop(("private_asaas_mac_orders", OID))
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_mismatched_private_binding_never_calls_provider(self):
        self.client.data[("private_asaas_mac_orders", OID)]["amount_cents"] = 999
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_inactive_seller_record_blocks_provider(self):
        self.client.data[("accounts", "seller1")]["role"] = "visitor"
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_suspended_seller_never_calls_provider(self):
        self.client.data[("accounts", "seller1")]["status"] = "suspended"
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_missing_seller_record_blocks_provider(self):
        self.client.data.pop(("accounts", "seller1"))
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_provider_identity_mismatch_never_commits(self):
        for field, bad in (("seller_id", "other"),
                           ("installation_id", "c"*32),
                           ("payment_id", "pay_wrong"),
                           ("amount_cents", 999)):
            with self.subTest(field=field), patch(
                 "mac_pix_emulator_reconciliation._guard"), patch(
                 "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
                receipt = dict(self.receipt, **{field: bad})
                with self.assertRaises(MacPaymentValidationError):
                    reconcile_and_fulfill_emulator_only(
                        self.client, OID, account_eligible=True, now=200,
                        payment_lookup=lambda _: receipt)
                commit.assert_not_called()

    def test_invalid_order_id_never_calls_provider(self):
        for bad in ("", "not-an-order", "A"*64, "a"*63):
            with self.subTest(bad=bad), patch(
                 "mac_pix_emulator_reconciliation._guard"):
                provider = unittest.mock.Mock()
                with self.assertRaises(MacPaymentValidationError):
                    reconcile_and_fulfill_emulator_only(
                        self.client, bad, account_eligible=True, now=200,
                        payment_lookup=provider)
                provider.assert_not_called()

    def test_ineligible_seller_never_calls_provider(self):
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=False, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_missing_order_never_calls_provider(self):
        self.client.data.pop(("activation_checkout_orders", OID))
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_provider_exception_never_commits(self):
        with patch("mac_pix_emulator_reconciliation._guard"), patch(
             "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
            def offline(_):
                raise MacPaymentValidationError("Provider unavailable")
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=offline)
            commit.assert_not_called()

    def test_invalid_clock_never_calls_provider(self):
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            for now in (0, -1, True, "200"):
                with self.subTest(now=now):
                    with self.assertRaises(MacPaymentValidationError):
                        reconcile_and_fulfill_emulator_only(
                            self.client, OID, account_eligible=True, now=now,
                            payment_lookup=provider)
            provider.assert_not_called()

    def test_sandbox_order_never_calls_provider(self):
        self.client.data[("activation_checkout_orders", OID)]["environment"] = "sandbox"
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_wrong_stored_order_identity_never_calls_provider(self):
        self.client.data[("activation_checkout_orders", OID)]["order_id"] = "c"*64
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()

    def test_non_dict_receipt_never_commits(self):
        with patch("mac_pix_emulator_reconciliation._guard"), patch(
             "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
            for receipt in (None, "paid", True, []):
                with self.subTest(receipt=receipt):
                    with self.assertRaises(MacPaymentValidationError):
                        reconcile_and_fulfill_emulator_only(
                            self.client, OID, account_eligible=True, now=200,
                            payment_lookup=lambda _: receipt)
            commit.assert_not_called()

    def test_missing_verified_flag_never_commits(self):
        receipt = dict(self.receipt)
        receipt.pop("verified")
        with patch("mac_pix_emulator_reconciliation._guard"), patch(
             "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=lambda _: receipt)
            commit.assert_not_called()

    def test_pending_provider_receipt_never_commits(self):
        receipt = dict(self.receipt, verified=False, status="PENDING")
        with patch("mac_pix_emulator_reconciliation._guard"), patch(
             "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=lambda _: receipt)
            commit.assert_not_called()

    def test_no_emulator_refuses_before_provider_lookup(self):
        provider = unittest.mock.Mock()
        with patch.dict(os.environ, {'FIRESTORE_EMULATOR_HOST': ''}):
            with self.assertRaises(Exception):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
        provider.assert_not_called()

    def test_full_mocked_provider_to_atomic_commit_once(self):
        from unittest.mock import patch as mock_patch
        from mac_pix_emulator_atomic_fulfillment import fulfill_mac_pix_emulator_only
        client = self.client
        transaction = client.transaction()
        def transactional(fn):
            def execute(*args):
                result = fn(transaction)
                transaction.commit()
                return result
            return execute
        with mock_patch.dict(os.environ, {"FIRESTORE_EMULATOR_HOST": "127.0.0.1:8080"}), mock_patch(
             "mac_pix_emulator_atomic_fulfillment.firestore.transactional", transactional):
            result = reconcile_and_fulfill_emulator_only(
                client, OID, account_eligible=True, now=200,
                payment_lookup=lambda order: dict(self.receipt))
            self.assertTrue(result["ok"])
            self.assertEqual(client.data[("credit_wallets", "seller1")]["balance"], 1)
            self.assertEqual(client.data[("installations", IID)]["expires_at"], 200 + 365*86400)
            before = dict(client.data)
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    client, OID, account_eligible=True, now=200,
                    payment_lookup=lambda order: dict(self.receipt))
            self.assertEqual(client.data, before)

    def test_verified_provider_reaches_atomic_adapter(self):
        with patch("mac_pix_emulator_reconciliation._guard"), patch(
             "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only",
             return_value={"ok": True}) as commit:
            provider = unittest.mock.Mock(return_value=self.receipt)
            result = reconcile_and_fulfill_emulator_only(
                self.client, OID, account_eligible=True, now=200,
                payment_lookup=provider)
            self.assertTrue(result["ok"])
            provider.assert_called_once()
            commit.assert_called_once()

    def test_provider_order_mismatch_blocks_writes(self):
        bad = dict(self.receipt, order_id="c"*64)
        with patch("mac_pix_emulator_reconciliation._guard"), patch(
             "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=lambda _: bad)
            commit.assert_not_called()

    def test_unverified_provider_receipt_blocks_writes(self):
        for receipt in (dict(self.receipt, verified=False),
                        dict(self.receipt, environment="sandbox")):
            with self.subTest(receipt=receipt), patch(
                 "mac_pix_emulator_reconciliation._guard"), patch(
                 "mac_pix_emulator_reconciliation.fulfill_mac_pix_emulator_only") as commit:
                with self.assertRaises(MacPaymentValidationError):
                    reconcile_and_fulfill_emulator_only(
                        self.client, OID, account_eligible=True, now=200,
                        payment_lookup=lambda _: receipt)
                commit.assert_not_called()

    def test_unbound_order_never_calls_provider(self):
        self.client.data[("activation_checkout_orders", OID)]["status"] = "pending"
        with patch("mac_pix_emulator_reconciliation._guard"):
            provider = unittest.mock.Mock()
            with self.assertRaises(MacPaymentValidationError):
                reconcile_and_fulfill_emulator_only(
                    self.client, OID, account_eligible=True, now=200,
                    payment_lookup=provider)
            provider.assert_not_called()


if __name__ == "__main__":
    unittest.main()
