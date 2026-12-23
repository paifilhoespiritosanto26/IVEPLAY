"""Firestore emulator integration: real transactions, no live Firebase project.

Run with FIRESTORE_EMULATOR_HOST and a demo-* project. The GitHub Actions
workflow starts an isolated emulator; these tests never contact Asaas.
"""
import os
import unittest
from google.cloud import firestore
from mac_pix_emulator_atomic_fulfillment import fulfill_mac_pix_emulator_only
from mac_pix_payment_validation import MacPaymentValidationError

OID, IID, PID = "a"*64, "b"*32, "pay_123"


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST")
                     and os.environ.get("MAC_PIX_REAL_EMULATOR_TESTS") == "yes",
                     "Requires isolated Firestore emulator")
class RealEmulatorAtomicTests(unittest.TestCase):
    def setUp(self):
        self.client = firestore.Client(project="demo-mac-pix-atomic")
        self.client.collection("activation_checkout_orders").document(OID).set({
            "order_id": OID, "seller_id": "seller1", "installation_id": IID,
            "environment": "production", "status": "bound", "amount_cents": 2000,
            "plan_months": 12, "duration_days": 365, "operation": "activation", "app": "pro",
            "mac": "AA:BB:CC", "key_hash": "key", "license_expires_at": 100})
        self.client.collection("private_asaas_mac_orders").document(OID).set({
            "order_id": OID, "seller_id": "seller1", "installation_id": IID,
            "environment": "production", "status": "bound", "amount_cents": 2000,
            "plan_months": 12, "duration_days": 365, "operation": "activation", "app": "pro",
            "mac": "AA:BB:CC", "key_hash": "key", "license_expires_at": 100,
            "payment_id": PID, "billing_type": "PIX", "currency": "BRL",
            "external_reference": "iveplay-mac-" + OID})
        self.client.collection("private_asaas_mac_payment_ids").document(PID).set({
            "order_id": OID})
        self.client.collection("installations").document(IID).set({
            "owner_id": "seller1", "app": "pro", "mac": "AA:BB:CC",
            "key_hash": "key", "expires_at": 100, "license_kind": "trial"})
        self.client.collection("credit_wallets").document("seller1").set({"balance": 2})
        self.client.collection("accounts").document("seller1").set({"role": "master_revenda", "status": "active", "blocked": False})
        self.client.collection("mac_pix_fulfillment_events").document(PID).delete()
        self.receipt = {
            "environment": "production", "verified": True, "order_id": OID,
            "payment_id": PID, "installation_id": IID, "seller_id": "seller1",
            "amount_cents": 2000}

    def test_commit_and_duplicate_payment(self):
        result = fulfill_mac_pix_emulator_only(
            self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertTrue(result["ok"])
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 1)
        self.assertEqual(self.client.collection("installations").document(
            IID).get().to_dict()["expires_at"], 200 + 365*86400)
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 1)

    def test_paid_renewal_extends_existing_expiry_once(self):
        expiry = 200 + 30 * 86400
        self.client.collection("activation_checkout_orders").document(OID).update({
            "operation": "renewal", "license_expires_at": expiry})
        self.client.collection("private_asaas_mac_orders").document(OID).update({
            "operation": "renewal", "license_expires_at": expiry})
        self.client.collection("installations").document(IID).update({
            "license_kind": "paid", "expires_at": expiry})
        result = fulfill_mac_pix_emulator_only(
            self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertEqual(result["expires_at"], expiry + 365 * 86400)
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 1)
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 1)

    def test_renewal_rejects_stale_activation_order_without_debit(self):
        self.client.collection("installations").document(IID).update({
            "license_kind": "paid"})
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())

    def test_device_change_does_not_write(self):
        self.client.collection("installations").document(IID).update({"mac": "CHANGED"})
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)

    def test_unverified_receipt_does_not_write(self):
        self.receipt["verified"] = False
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)

    def test_missing_seller_in_transaction_does_not_write(self):
        self.client.collection("accounts").document("seller1").delete()
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)

    def test_inactive_seller_record_does_not_write(self):
        self.client.collection("accounts").document("seller1").update({"role": "visitor"})
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)

    def test_seller_blocked_in_transaction_does_not_write(self):
        self.client.collection("accounts").document("seller1").update({"blocked": True})
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)

    def test_ineligible_seller_does_not_write(self):
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=False, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("credit_wallets").document(
            "seller1").get().to_dict()["balance"], 2)
        self.assertEqual(self.client.collection("installations").document(
            IID).get().to_dict()["license_kind"], "trial")

    def test_insufficient_credits_does_not_write(self):
        self.client.collection("credit_wallets").document("seller1").update(
            {"balance": 0})
        with self.assertRaises(MacPaymentValidationError):
            fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)
        self.assertIsNone(self.client.collection("mac_pix_fulfillment_events").document(
            PID).get().to_dict())
        self.assertEqual(self.client.collection("installations").document(
            IID).get().to_dict()["license_kind"], "trial")


if __name__ == "__main__":
    unittest.main()
