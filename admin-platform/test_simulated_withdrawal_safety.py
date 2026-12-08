"""Withdrawal invariants on a disposable emulator, no external payments."""
import os
import hashlib
import unittest
import uuid
from google.cloud import firestore
from firestore_wallet_simulation import reserve, settle, split_withdrawal

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires Firestore emulator")
class WithdrawalSafetyTests(unittest.TestCase):
    def setUp(self):
        self.client=firestore.Client(project="demo-iveplay-withdraw-"+uuid.uuid4().hex[:5])
        self.addCleanup(self.client.close)
        self.seller="seller"
        self.request="withdraw_"+uuid.uuid4().hex
        wallets=self.client.collection("sim_wallets")
        self.wallet=wallets.document(self.seller)
        self.founder=wallets.document("founder")
        self.wallet.set({"available":10000,"reserved":0})
        self.founder.set({"available":0,"reserved":0})
        self.operation=self.wallet.collection("withdrawals").document(self.request)
        self.fee=self.founder.collection("fee_entries").document(hashlib.sha256((self.seller+":"+self.request).encode()).hexdigest())
        for doc in (self.wallet,self.founder,self.operation,self.fee):
            self.addCleanup(doc.delete)

    def test_fee_once_on_success(self):
        pending=reserve(self.client,self.seller,self.request,10000)
        self.assertEqual((pending["net"],pending["fee"]),(9700,300))
        self.assertEqual(self.founder.get().to_dict()["available"],0)
        reserve(self.client,self.seller,self.request,10000)
        settle(self.client,self.seller,self.request,True)
        settle(self.client,self.seller,self.request,True)
        self.assertEqual(self.wallet.get().to_dict(),{"available":0,"reserved":0})
        self.assertEqual(self.founder.get().to_dict()["available"],300)
        self.assertEqual(self.fee.get().to_dict()["amount"],300)

    def test_failure_restores_balance(self):
        reserve(self.client,self.seller,self.request,10000)
        settle(self.client,self.seller,self.request,False)
        settle(self.client,self.seller,self.request,False)
        self.assertEqual(self.wallet.get().to_dict(),{"available":10000,"reserved":0})
        self.assertEqual(self.founder.get().to_dict()["available"],0)
        self.assertFalse(self.fee.get().exists)
        with self.assertRaises(ValueError):
            settle(self.client,self.seller,self.request,True)

    def test_invalid_balance(self):
        self.wallet.update({"reserved":-1})
        with self.assertRaises(ValueError):
            reserve(self.client,self.seller,self.request,1000)
        self.assertFalse(self.operation.get().exists)

    def test_invalid_founder_balance_keeps_reservation(self):
        reserve(self.client,self.seller,self.request,10000)
        self.founder.update({"available":-1})
        with self.assertRaises(ValueError):
            settle(self.client,self.seller,self.request,True)
        self.assertEqual(self.operation.get().to_dict()["status"],"pending")
        self.assertEqual(self.wallet.get().to_dict()["reserved"],10000)
        self.assertFalse(self.fee.get().exists)

    def test_fee_rounding(self):
        self.assertEqual(split_withdrawal(50),(48,2))
        self.assertEqual(split_withdrawal(10000),(9700,300))

if __name__=="__main__":
    unittest.main()
