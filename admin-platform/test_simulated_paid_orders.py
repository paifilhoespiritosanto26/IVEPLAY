"""Paid order fulfillment integration tests, disposable emulator only."""
import os
import unittest
import uuid
from google.cloud import firestore
from simulated_paid_credit_orders import fulfill as credits
from simulated_paid_subscription_orders import fulfill as renew

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires Firestore emulator")
class PaidOrderTests(unittest.TestCase):
    def setUp(self):
        self.client = firestore.Client(project="demo-iveplay-paid-tests")
        self.addCleanup(self.client.close)
        self.buyer = "buyer_" + uuid.uuid4().hex
        self.seller = "seller_" + uuid.uuid4().hex
        self.payment = "pay_" + uuid.uuid4().hex
        self.now = 1800000000

    def put(self, collection, key, data):
        ref = self.client.collection(collection).document(key)
        self.addCleanup(ref.delete)
        ref.set(data)
        return ref

    def setup_credit(self, status="verified_paid"):
        self.put("sim_paid_credit_orders", self.payment, {"environment":"simulation","status":status,"payment_id":self.payment,"buyer":self.buyer,"seller":self.seller,"quantity":5})
        self.addCleanup(self.client.collection("sim_credit_fulfillments").document(self.payment).delete)
        self.source = self.put("sim_credit_accounts", self.seller, {"active":True,"balance":10})
        self.target = self.put("sim_credit_accounts", self.buyer, {"active":True,"seller":self.seller,"balance":2})

    def setup_renewal(self, status="verified_paid"):
        self.put("sim_paid_subscription_orders", self.payment, {"environment":"simulation","status":status,"payment_id":self.payment,"buyer":self.buyer,"seller":self.seller})
        self.addCleanup(self.client.collection("sim_subscription_fulfillments").document(self.payment).delete)
        self.put("sim_subscription_accounts", self.seller, {"active":True,"unlimited":True})
        self.target = self.put("sim_subscription_accounts", self.buyer, {"active":True,"seller":self.seller,"mode":"monthly","paid_until":self.now+86400})

    def test_credits_once(self):
        self.setup_credit()
        self.assertTrue(credits(self.client,self.payment)["fulfilled"])
        self.assertTrue(credits(self.client,self.payment)["replayed"])
        self.assertEqual(self.source.get().to_dict()["balance"],5)
        self.assertEqual(self.target.get().to_dict()["balance"],7)

    def test_unpaid_credits(self):
        self.setup_credit("pending")
        with self.assertRaises(ValueError):
            credits(self.client,self.payment)
        self.assertEqual(self.target.get().to_dict()["balance"],2)

    def test_wrong_seller(self):
        self.setup_credit()
        self.target.update({"seller":"different_seller"})
        with self.assertRaises(ValueError):
            credits(self.client,self.payment)

    def test_renewal_preserves_days_and_replays(self):
        self.setup_renewal()
        expected=self.now+31*86400
        self.assertEqual(renew(self.client,self.payment,self.now)["paid_until"],expected)
        self.assertTrue(renew(self.client,self.payment,self.now)["replayed"])
        self.assertEqual(self.target.get().to_dict()["paid_until"],expected)

    def test_unpaid_renewal(self):
        self.setup_renewal("pending")
        with self.assertRaises(ValueError):
            renew(self.client,self.payment,self.now)
        self.assertEqual(self.target.get().to_dict()["paid_until"],self.now+86400)

if __name__ == "__main__":
    unittest.main()
