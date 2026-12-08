"""Integration tests: disposable Firestore emulator only."""
import os
import unittest
import uuid
from google.cloud import firestore
from firestore_wallet_simulation import credit_verified_simulated_sale

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires Firestore emulator")
class SimulatedSaleTests(unittest.TestCase):
    def setUp(self):
        self.client = firestore.Client(project="demo-iveplay-wallet-tests")
        self.seller = "seller_" + uuid.uuid4().hex
        self.other = "seller_" + uuid.uuid4().hex
        self.payment = "pay_" + uuid.uuid4().hex
        self.addCleanup(self.client.close)
        self.addCleanup(self.client.collection("sim_wallets").document(self.seller).delete)
        self.addCleanup(self.client.collection("sim_wallets").document(self.other).delete)
        self.addCleanup(self.client.collection("sim_sale_deposits").document(self.payment).delete)

    def deposit(self, seller=None, cents=1000):
        return credit_verified_simulated_sale(self.client, seller or self.seller, self.payment, cents)

    def balance(self, seller):
        return self.client.collection("sim_wallets").document(seller).get().to_dict()

    def test_deposit_once(self):
        self.assertEqual(self.deposit(), {"credited":True,"replayed":False})
        self.assertEqual(self.deposit(), {"credited":False,"replayed":True})
        self.assertEqual(self.balance(self.seller)["available"], 1000)

    def test_conflicting_seller(self):
        self.deposit()
        with self.assertRaises(ValueError):
            self.deposit(self.other)
        self.assertIsNone(self.balance(self.other))
        self.assertEqual(self.balance(self.seller)["available"], 1000)

    def test_conflicting_amount(self):
        self.deposit()
        with self.assertRaises(ValueError):
            self.deposit(cents=2000)
        self.assertEqual(self.balance(self.seller)["available"], 1000)

    def test_invalid_amount(self):
        for cents in (0, -1, True, 1.5, 100000001):
            with self.subTest(cents=cents), self.assertRaises(ValueError):
                self.deposit(cents=cents)
        self.assertIsNone(self.balance(self.seller))

if __name__ == "__main__":
    unittest.main()
