import os
import unittest
import uuid
from google.cloud import firestore
from firestore_wallet_simulation import split_withdrawal, reserve, settle

class WalletFeeTests(unittest.TestCase):
    def test_amounts(self):
        self.assertEqual(split_withdrawal(100000), (97000,3000))
        self.assertEqual(split_withdrawal(10000), (9700,300))
        self.assertEqual(split_withdrawal(50), (48,2))
        self.assertEqual(split_withdrawal(1), (1,0))
        self.assertEqual(split_withdrawal(33), (32,1))
    def test_invalid(self):
        for amount in (0,-1,True,100.0,100000001):
            with self.assertRaises(ValueError):
                split_withdrawal(amount)

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Emulator required")
class WalletTransactionTests(unittest.TestCase):
    def setUp(self):
        self.client = firestore.Client(project="demo-wallet-"+uuid.uuid4().hex[:12])
        self.seller = self.client.collection("sim_wallets").document("seller")
        self.founder = self.client.collection("sim_wallets").document("founder")
        self.seller.set({"available":100000,"reserved":0})
    def test_success_and_replay(self):
        reserve(self.client,"seller","req",10000)
        reserve(self.client,"seller","req",10000)
        with self.assertRaises(ValueError):
            reserve(self.client,"seller","req",20000)
        self.assertEqual(self.seller.get().to_dict(), {"available":90000,"reserved":10000})
        self.assertFalse(self.founder.get().exists)
        settle(self.client,"seller","req",True)
        settle(self.client,"seller","req",True)
        self.assertEqual(self.founder.get().to_dict()["available"],300)
        self.assertEqual(self.seller.get().to_dict(), {"available":90000,"reserved":0})
        with self.assertRaises(ValueError):
            settle(self.client,"seller","req",False)
    def test_failure_and_insufficient_balance(self):
        reserve(self.client,"seller","req",100000)
        with self.assertRaises(ValueError):
            reserve(self.client,"seller","other",100)
        settle(self.client,"seller","req",False)
        settle(self.client,"seller","req",False)
        self.assertEqual(self.seller.get().to_dict(), {"available":100000,"reserved":0})
        self.assertFalse(self.founder.get().exists)
