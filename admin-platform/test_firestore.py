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
        args=(self.c,"chef","master","plan-chef-00000001",5000)
        with self.assertRaises(ActivationError):
            grant_monthly_plan(*args[:-1],15000,timestamp=self.t)
        r=grant_monthly_plan(*args,timestamp=self.t)
        self.assertEqual(r["unlimited_until"],self.t+30*self.day)
        self.assertTrue(grant_monthly_plan(*args,timestamp=self.t)["replayed"])
        self.assertEqual(self.get("credit_wallets","master")["balance"],2)
        activate_annual(self.c,"master","device","activate-000000001",timestamp=self.t)
        self.assertEqual(self.get("credit_wallets","master")["balance"],2)
    def test_master_plan_from_ultra(self):
        grant_monthly_plan(self.c,"ultra","master","plan-ultra-0000001",5000,timestamp=self.t)
        self.assertEqual(self.get("reseller_subscriptions","master")["seller_id"],"ultra")
        with self.assertRaises(ActivationError):
            grant_monthly_plan(self.c,"ultra","other","plan-other-0000001",5000,timestamp=self.t)
        with self.assertRaises(ActivationError):
            grant_monthly_plan(self.c,"master","other","plan-other-0000002",5000,timestamp=self.t)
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

    def test_new_customer_trial_preview(self):
        from firestore_devices import register, status
        first=register(self.c,"original","a"*64,registration_hint="1"*64,registration_trial_preview=True)
        second=register(self.c,"original","b"*64,registration_hint="2"*64,registration_trial_preview=True)
        for device,key in [(first,"a"*64),(second,"b"*64)]:
            state=status(self.c,device["id"],key)
            self.assertTrue(state["active"])
            self.assertTrue(state["trial_used"])
            row=self.get("installations",device["id"])
            self.assertEqual(row["expires_at"]-row["trial_started_at"],3*self.day)
        repeat=register(self.c,"original","c"*64,registration_hint="1"*64,registration_trial_preview=True)
        self.assertFalse(status(self.c,repeat["id"],"c"*64)["active"])
        self.assertNotEqual(repeat["id"],first["id"])
        self.assertEqual(register(self.c,"original","a"*64,registration_hint="1"*64,registration_trial_preview=True)["id"],first["id"])

    def test_scoped_original_trial_records_hint(self):
        from firestore_devices import register, scoped_original_trial_status, digest
        self.put("system","homologation_guard",{"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True})
        key="d"*64
        hint="3"*64
        device=register(self.c,"original",key,registration_hint=hint)
        state=scoped_original_trial_status(self.c,device["id"],key,device["mac"])
        self.assertTrue(state["active"])
        row=self.get("installations",device["id"])
        index=self.get("registration_hint_index",digest("v1:original:"+hint))
        self.assertEqual(index["trial_started_at"],row["trial_started_at"])
        self.assertEqual(index["trial_expires_at"],row["expires_at"])
        self.assertEqual(scoped_original_trial_status(self.c,device["id"],key,device["mac"])["expires_at"],state["expires_at"])

    def test_bounded_customer_admission(self):
        from firestore_devices import register, status, DeviceError
        def enroll(n, hint=None):
            return register(self.c,"original",format(n,"064x"),registration_hint=format(n if hint is None else hint,"064x"),customer_trial_preview=True)
        with self.assertRaises(DeviceError):
            enroll(1)
        self.put("system","homologation_guard",{"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True})
        first=enroll(1)
        self.assertTrue(status(self.c,first["id"],format(1,"064x"))["active"])
        repeat=enroll(9,1)
        self.assertFalse(status(self.c,repeat["id"],format(9,"064x"))["active"])
        self.assertEqual(enroll(1)["id"],first["id"])
        for n in range(2,6):
            device=enroll(n)
            row=self.get("installations",device["id"])
            self.assertEqual(row["expires_at"]-row["trial_started_at"],3*self.day)
        excess=enroll(6)
        self.assertFalse(status(self.c,excess["id"],format(6,"064x"))["active"])
        self.assertEqual(self.get("system","customer_trial_preview_original_v1")["count"],5)
