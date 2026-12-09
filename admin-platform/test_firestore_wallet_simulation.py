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

    def test_mac_net_deposit_and_founder_fee(self):
        from decimal import Decimal
        from asaas_mac_checkout import verified_net_cents
        from firestore_wallet_simulation import credit_verified_simulated_sale
        self.seller.set({"available":0,"reserved":0})
        binding={"customer_id":"cus_test","external_reference":"iveplay-mac-fixture","amount_cents":2000}
        payment={"id":"pay_fixture","customer":"cus_test","externalReference":"iveplay-mac-fixture",
                 "billingType":"PIX","status":"RECEIVED","deleted":False,
                 "value":Decimal("20.00"),"netValue":Decimal("19.00")}
        receipt=verified_net_cents(payment,"pay_fixture",binding)
        self.assertEqual(receipt["provider_fee_cents"],100)
        self.assertTrue(credit_verified_simulated_sale(self.client,"seller","pay_fixture",receipt["net_cents"])["credited"])
        self.assertTrue(credit_verified_simulated_sale(self.client,"seller","pay_fixture",receipt["net_cents"])["replayed"])
        self.assertEqual(self.seller.get().to_dict(),{"available":1900,"reserved":0})
        self.assertFalse(self.founder.get().exists)
        with self.assertRaises(ValueError):
            credit_verified_simulated_sale(self.client,"seller","pay_fixture",2000)
        with self.assertRaises(ValueError):
            credit_verified_simulated_sale(self.client,"other","pay_fixture",1900)
        withdrawal=reserve(self.client,"seller","mac_withdrawal",1900)
        self.assertEqual((withdrawal["net"],withdrawal["fee"]),(1843,57))
        self.assertFalse(self.founder.get().exists)
        settle(self.client,"seller","mac_withdrawal",True)
        settle(self.client,"seller","mac_withdrawal",True)
        self.assertEqual(self.founder.get().to_dict()["available"],57)
        self.assertEqual(self.seller.get().to_dict(),{"available":0,"reserved":0})
        self.assertEqual(100+1843+57,2000)

    def test_mac_net_failed_withdrawal_preserves_balance(self):
        from firestore_wallet_simulation import credit_verified_simulated_sale
        self.seller.set({"available":0,"reserved":0})
        credit_verified_simulated_sale(self.client,"seller","pay_fixture_small",400)
        request=reserve(self.client,"seller","failed_mac_withdrawal",400)
        self.assertEqual((request["net"],request["fee"]),(388,12))
        settle(self.client,"seller","failed_mac_withdrawal",False)
        settle(self.client,"seller","failed_mac_withdrawal",False)
        self.assertEqual(self.seller.get().to_dict(),{"available":400,"reserved":0})
        self.assertFalse(self.founder.get().exists)
