import os
import unittest
import uuid
from unittest.mock import Mock, patch
from google.cloud import firestore
from mac_production_transaction_preview import rehearse_mac_fulfillment
from mac_license_transition_preflight import MacTransitionError
import test_mac_license_transition_preflight as fixtures


class PreviewGuardTests(unittest.TestCase):
    def test_no_real_database_or_missing_emulator(self):
        with patch.dict(os.environ, {"FIRESTORE_EMULATOR_HOST": "localhost:8080"}):
            with self.assertRaises(RuntimeError):
                rehearse_mac_fulfillment(Mock(project="iveplay"), "b"*64, {}, 1)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                rehearse_mac_fulfillment(Mock(project="demo-preview"), "b"*64, {}, 1)


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class PreviewTransactionTests(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-mac-tx-"+uuid.uuid4().hex[:10])
        f = fixtures.FulfillmentPlanningTests("test_combined_records")
        f.setUp()
        self.now = f.now
        self.ident = f.rows[0]["installation_id"]
        self.order_id = f.rows[1]["order_id"]
        self.pid = f.rows[0]["payment_id"]
        order = dict(f.rows[1], status="payment_bound", customer_id="cus_test",
                     billing_type="PIX")
        self.payment = dict(id=self.pid, status="RECEIVED", deleted=False,
                            billingType="PIX", customer="cus_test",
                            externalReference=order["external_reference"], value=20, netValue=19)
        self.doc("preview_mac_orders", self.order_id).set(order)
        self.doc("preview_mac_payment_index", self.pid).set({"order_id": self.order_id})
        self.doc("accounts", "root").set({"role":"super_admin", "status":"active"})
        self.doc("accounts", "seller").set(dict(f.account, parent_id="root"))
        self.doc("installations", self.ident).set(f.device)
        self.doc("credit_wallets", "seller").set(f.credits)
        self.doc("preview_mac_pending", self.ident).set(f.pending)
        self.doc("preview_mac_wallets", "seller").set(dict(
            seller_id="seller", environment="production", currency="BRL",
            available_cents=1000, reserved_cents=300, revision=4))

    def tearDown(self):
        for col in self.db.collections():
            for doc in col.list_documents():
                doc.delete()
        self.db.close()

    def doc(self, col, key):
        return self.db.collection(col).document(key)

    def run_payment(self):
        return rehearse_mac_fulfillment(self.db, self.order_id, self.payment, self.now)

    def test_atomic_success_and_replay(self):
        first = self.run_payment()
        self.assertFalse(first["replayed"])
        self.assertEqual(first["expires_at"], self.now+365*86400)
        self.assertEqual(self.run_payment(), dict(first, replayed=True))
        self.assertEqual(self.doc("credit_wallets", "seller").get().to_dict()["balance"], 2)
        wallet = self.doc("preview_mac_wallets", "seller").get().to_dict()
        self.assertEqual((wallet["available_cents"],wallet["reserved_cents"],wallet["revision"]),
                         (2900,300,5))
        self.assertEqual(self.doc("installations", self.ident).get().to_dict()["license_kind"], "paid")
        self.assertFalse(self.doc("preview_mac_pending",self.ident).get().exists)
        self.assertEqual(len(list(self.db.collection("preview_mac_deposits").stream())),1)

    def test_concurrent_duplicate_payment_only_fulfills_once(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        barrier = Barrier(2)
        def confirm():
            barrier.wait(timeout=10)
            return self.run_payment()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: confirm(), range(2)))
        self.assertEqual(sorted(r["replayed"] for r in results), [False, True])
        self.assertEqual({r["expires_at"] for r in results}, {self.now+365*86400})
        self.assertEqual(self.doc("credit_wallets", "seller").get().to_dict()["balance"], 2)
        wallet = self.doc("preview_mac_wallets", "seller").get().to_dict()
        self.assertEqual((wallet["available_cents"], wallet["revision"]), (2900, 5))
        self.assertEqual(len(list(self.db.collection("preview_mac_deposits").stream())), 1)

    def test_conflicting_deposit_replay_fails_without_second_credit(self):
        self.run_payment()
        self.doc("preview_mac_deposits", self.pid).update({"amount_cents": 2000})
        with self.assertRaises(MacTransitionError):
            self.run_payment()
        self.assertEqual(self.doc("preview_mac_wallets", "seller").get().to_dict()["available_cents"], 2900)
        self.assertEqual(self.doc("credit_wallets", "seller").get().to_dict()["balance"], 2)

    def test_blocked_device_cannot_be_activated_by_payment(self):
        self.doc("installations", self.ident).update({"blocked": True})
        with self.assertRaises(MacTransitionError):
            self.run_payment()
        self.assert_unchanged()

    def test_invalid_payment_and_wrong_index_leave_state_unchanged(self):
        self.payment["status"]="PENDING"
        with self.assertRaises(MacTransitionError):
            self.run_payment()
        self.payment["status"]="RECEIVED"
        self.doc("preview_mac_payment_index",self.pid).update({"order_id":"c"*64})
        with self.assertRaises(MacTransitionError):
            self.run_payment()
        self.assert_unchanged()

    def test_insufficient_credits_leave_state_unchanged(self):
        self.doc("credit_wallets","seller").update({"balance":0})
        with self.assertRaises(MacTransitionError):
            self.run_payment()
        self.assert_unchanged()

    def assert_unchanged(self):
        self.assertEqual(self.doc("installations",self.ident).get().to_dict()["license_kind"],"trial")
        self.assertEqual(self.doc("preview_mac_wallets","seller").get().to_dict()["available_cents"],1000)
        self.assertFalse(self.doc("preview_mac_deposits",self.pid).get().exists)
        self.assertTrue(self.doc("preview_mac_pending",self.ident).get().exists)
