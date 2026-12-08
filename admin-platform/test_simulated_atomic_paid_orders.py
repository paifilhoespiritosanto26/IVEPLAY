"""Atomic order tests; requires disposable Firestore emulator."""
import os
import unittest
import uuid
from google.cloud import firestore
from simulated_atomic_paid_orders import fulfill_paid_order

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires Firestore emulator")
class AtomicPaidOrderTests(unittest.TestCase):
    def setUp(self):
        self.client = firestore.Client(project="demo-iveplay-atomic-tests")
        self.addCleanup(self.client.close)
        self.seller = "seller_" + uuid.uuid4().hex
        self.buyer = "buyer_" + uuid.uuid4().hex
        self.payment = "pay_" + uuid.uuid4().hex
        self.now = 1800000000
        for collection in ("sim_atomic_fulfillments","sim_sale_deposits"):
            self.addCleanup(self.client.collection(collection).document(self.payment).delete)
        self.wallet = self.put("sim_wallets",self.seller,{"available":200,"reserved":50})
        self.entry = self.wallet.collection("sale_entries").document(self.payment)
        self.addCleanup(self.entry.delete)
        inbox = self.client.collection("sim_notification_inboxes")
        self.seller_notice = inbox.document(self.seller).collection("items").document("sale_"+self.payment)
        self.buyer_notice = inbox.document(self.buyer).collection("items").document("delivery_"+self.payment)
        self.addCleanup(self.seller_notice.delete)
        self.addCleanup(self.buyer_notice.delete)

    def put(self,collection,key,data):
        doc=self.client.collection(collection).document(key)
        self.addCleanup(doc.delete)
        doc.set(data)
        return doc

    def prepare(self,kind="credits",balance=10):
        self.order=self.put("sim_verified_orders",self.payment,dict(environment="simulation",status="verified_paid",payment_id=self.payment,seller=self.seller,buyer=self.buyer,kind=kind,amount_cents=1000,verified_cents=1000,quantity=5))
        collection="sim_credit_accounts" if kind=="credits" else "sim_subscription_accounts"
        self.source=self.put(collection,self.seller,dict(active=True,balance=balance,unlimited=kind=="monthly"))
        self.target=self.put(collection,self.buyer,dict(active=True,seller=self.seller,balance=2,mode="monthly",paid_until=self.now+86400))

    def run_order(self):
        return fulfill_paid_order(self.client,self.payment,self.now)

    def assert_unchanged(self):
        self.assertEqual(self.wallet.get().to_dict(),{"available":200,"reserved":50})
        self.assertEqual(self.target.get().to_dict()["balance"],2)
        self.assertFalse(self.client.collection("sim_atomic_fulfillments").document(self.payment).get().exists)
        self.assertFalse(self.client.collection("sim_sale_deposits").document(self.payment).get().exists)
        self.assertFalse(self.entry.get().exists)
        self.assertFalse(self.seller_notice.get().exists)
        self.assertFalse(self.buyer_notice.get().exists)

    def test_credit_and_deposit_once(self):
        self.prepare()
        self.assertFalse(self.run_order()["replayed"])
        self.assertTrue(self.run_order()["replayed"])
        self.assertEqual(self.wallet.get().to_dict(),{"available":1200,"reserved":50})
        self.assertEqual(self.source.get().to_dict()["balance"],5)
        self.assertEqual(self.target.get().to_dict()["balance"],7)

    def test_renewal_and_deposit_once(self):
        self.prepare("monthly")
        expected=self.now+31*86400
        self.assertEqual(self.run_order()["paid_until"],expected)
        self.assertTrue(self.run_order()["replayed"])
        self.assertEqual(self.target.get().to_dict()["paid_until"],expected)
        self.assertEqual(self.wallet.get().to_dict()["available"],1200)

    def test_credit_statement_once(self):
        self.prepare()
        self.run_order()
        self.assertTrue(self.run_order()["replayed"])
        self.assertEqual(self.entry.get().to_dict(), {"seller_id":self.seller,"kind":"credit_sale","amount":1000,"mode":"simulation","created_at":self.now})
        self.assertEqual(len(list(self.wallet.collection("sale_entries").stream())),1)

    def test_subscription_statement_once(self):
        self.prepare("monthly")
        self.run_order()
        self.assertTrue(self.run_order()["replayed"])
        self.assertEqual(self.entry.get().to_dict(), {"seller_id":self.seller,"kind":"subscription_sale","amount":1000,"mode":"simulation","created_at":self.now})
        self.assertEqual(len(list(self.wallet.collection("sale_entries").stream())),1)

    def test_credit_notices_once(self):
        self.prepare()
        self.run_order()
        self.assertTrue(self.run_order()["replayed"])
        self.assertEqual(self.seller_notice.get().to_dict()["category"],"sales")
        self.assertEqual(self.buyer_notice.get().to_dict()["category"],"credits")
        self.assertEqual(self.buyer_notice.get().to_dict()["environment"],"simulation")
        self.assertEqual(len(list(self.seller_notice.parent.stream())),1)
        self.assertEqual(len(list(self.buyer_notice.parent.stream())),1)

    def test_renewal_notices_once(self):
        self.prepare("monthly")
        self.run_order()
        self.assertTrue(self.run_order()["replayed"])
        self.assertEqual(self.seller_notice.get().to_dict()["category"],"sales")
        self.assertEqual(self.buyer_notice.get().to_dict()["category"],"renewals")
        self.assertEqual(len(list(self.seller_notice.parent.stream())),1)
        self.assertEqual(len(list(self.buyer_notice.parent.stream())),1)

    def test_insufficient_credits_no_deposit(self):
        self.prepare(balance=4)
        with self.assertRaises(ValueError):
            self.run_order()
        self.assert_unchanged()
        self.assertEqual(self.source.get().to_dict()["balance"],4)

    def test_wrong_payment_amount_no_deposit(self):
        self.prepare()
        self.order.update({"verified_cents":999})
        with self.assertRaises(ValueError):
            self.run_order()
        self.assert_unchanged()

    def test_wrong_seller_no_deposit(self):
        self.prepare()
        self.target.update({"seller":"wrong"})
        with self.assertRaises(ValueError):
            self.run_order()
        self.assert_unchanged()

    def test_unpaid_no_deposit(self):
        self.prepare()
        self.order.update({"status":"pending"})
        with self.assertRaises(ValueError):
            self.run_order()
        self.assert_unchanged()

if __name__=="__main__":
    unittest.main()
