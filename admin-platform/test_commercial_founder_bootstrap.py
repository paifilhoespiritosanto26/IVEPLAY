import unittest
from unittest.mock import Mock
from werkzeug.security import check_password_hash
from commercial_founder_bootstrap import guard,plan_founder,create_records,BootstrapError

class FounderBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.env={"IVEPLAY_COMMERCIAL_BOOTSTRAP_ENABLED":"yes",
                  "IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT":"iveplay-fbbac",
                  "IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE":"(default)"}
        self.records=plan_founder("fundador","a-long-test-password","a"*32,1000)
        self.client=Mock()
        self.tx=Mock()
        self.docs={}
        def collection(name):
            col=Mock()
            col.limit.return_value.stream.return_value=[]
            col.document.side_effect=lambda key:self.docs.setdefault((name,key),Mock(**{"get.return_value.exists":False}))
            return col
        self.client.collection.side_effect=collection
        self.docs["system","commercial_guard"]=Mock(**{"get.return_value.to_dict.return_value":{
            "purpose":"iveplay-commercial","project":"iveplay-fbbac","database":"(default)","synthetic_data_only":False}})
        self.docs["system","homologation_guard"]=Mock(**{"get.return_value.exists":False})
    def write(self):
        create_records(self.client,self.tx,self.records,"iveplay-fbbac","(default)")
    def test_disabled_by_default(self):
        with self.assertRaises(BootstrapError):guard({})
    def test_no_emulator_or_active_checkout(self):
        for key in ("FIRESTORE_EMULATOR_HOST","IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED",
                    "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED","IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED"):
            with self.assertRaises(BootstrapError):guard(dict(self.env,**{key:"yes"}))
        guard(self.env)
    def test_password_hashed_and_zero_wallets(self):
        rows={col:row for col,key,row in self.records}
        self.assertTrue(check_password_hash(rows["accounts"]["password_hash"],"a-long-test-password"))
        self.assertEqual(rows["accounts"]["role"],"super_admin")
        self.assertEqual(rows["commercial_wallets"]["available_cents"],0)
        self.assertEqual(rows["credit_wallets"]["balance"],0)
    def test_atomic_create_only(self):
        self.write()
        self.assertEqual(self.tx.create.call_count,5)
        self.tx.update.assert_not_called()
        self.tx.set.assert_not_called()
    def test_existing_founder_refused(self):
        self.docs["system","super_admin"]=Mock(**{"get.return_value.exists":True})
        with self.assertRaises(BootstrapError):self.write()
        self.tx.create.assert_not_called()
    def test_guard_mismatch_refused(self):
        self.docs["system","commercial_guard"].get.return_value.to_dict.return_value={}
        with self.assertRaises(BootstrapError):self.write()
        self.tx.create.assert_not_called()
    def test_synthetic_guard_refused(self):
        self.docs["system","homologation_guard"].get.return_value.exists=True
        with self.assertRaises(BootstrapError):self.write()
        self.tx.create.assert_not_called()
