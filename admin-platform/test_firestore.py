"""Integration tests against a disposable Firestore emulator only."""
import os
import time
import unittest
import uuid
from google.cloud import firestore
from firestore_activation import activate_annual, ActivationError
from firestore_credits import transfer_credits
from firestore_plans import grant_monthly_plan

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires local Firestore emulator")
class FirestoreTests(unittest.TestCase):
    def setUp(self):
        self.c=firestore.Client(project="demo-iveplay-"+uuid.uuid4().hex[:12])
        self.t=int(time.time())
        self.day=86400
        for key,role,parent in [("chef","super_admin",None),("ultra","ultra_master","chef"),("master","master_revenda","ultra"),("other","master_revenda","chef")]:
            self.put("accounts",key,{"role":role,"parent_id":parent,"status":"active","expires_at":None if parent is None else self.t+365*self.day})
        self.put("credit_wallets","ultra",{"balance":10,"unlimited_until":self.t+90*self.day})
        self.put("credit_wallets","master",{"balance":2})
        self.put("installations","device",{"owner_id":"master","blocked":False,"expires_at":None,"trial_started_at":None})
    def put(self,col,key,value):
        self.c.collection(col).document(key).set(value)
    def get(self,col,key):
        return self.c.collection(col).document(key).get().to_dict()
    def tearDown(self):
        for col in self.c.collections():
            for doc in col.list_documents():
                doc.delete()
        self.c.close()
    def test_master_plan_from_chef(self):
        args=(self.c,"chef","master","plan-chef-00000001",15000)
        r=grant_monthly_plan(*args,timestamp=self.t)
        self.assertEqual(r["unlimited_until"],self.t+30*self.day)
        self.assertTrue(grant_monthly_plan(*args,timestamp=self.t)["replayed"])
        self.assertEqual(self.get("credit_wallets","master")["balance"],2)
        activate_annual(self.c,"master","device","activate-000000001",timestamp=self.t)
        self.assertEqual(self.get("credit_wallets","master")["balance"],2)
    def test_master_plan_from_ultra(self):
        grant_monthly_plan(self.c,"ultra","master","plan-ultra-0000001",10000,timestamp=self.t)
        self.assertEqual(self.get("reseller_subscriptions","master")["seller_id"],"ultra")
        with self.assertRaises(ActivationError):
            grant_monthly_plan(self.c,"ultra","other","plan-other-0000001",10000,timestamp=self.t)
        with self.assertRaises(ActivationError):
            grant_monthly_plan(self.c,"master","other","plan-other-0000002",10000,timestamp=self.t)
    def test_credit_transfer_and_replay(self):
        args=(self.c,"chef","master",3,"transfer-000000001")
        transfer_credits(*args,timestamp=self.t)
        self.assertTrue(transfer_credits(*args,timestamp=self.t)["replayed"])
        self.assertEqual(self.get("credit_wallets","master")["balance"],5)
        with self.assertRaises(ActivationError):
            transfer_credits(self.c,"master","other",1,"transfer-000000002",timestamp=self.t)
    def test_activation_replay_and_balance(self):
        args=(self.c,"master","device","activate-000000002")
        r=activate_annual(*args,timestamp=self.t)
        self.assertEqual(r["expires_at"],self.t+365*self.day)
        self.assertTrue(activate_annual(*args,timestamp=self.t)["replayed"])
        self.assertEqual(self.get("credit_wallets","master")["balance"],1)
    def test_expired_plan_uses_balance(self):
        self.put("credit_wallets","master",{"balance":2,"unlimited_until":self.t-1})
        activate_annual(self.c,"master","device","activate-000000003",timestamp=self.t)
        self.assertEqual(self.get("credit_wallets","master")["balance"],1)
    def test_blocked_superior(self):
        self.c.collection("accounts").document("ultra").update({"status":"blocked"})
        with self.assertRaises(ActivationError):
            activate_annual(self.c,"master","device","activate-000000004",timestamp=self.t)
        self.assertEqual(self.get("credit_wallets","master")["balance"],2)
