import unittest
from unittest.mock import Mock,patch
from commercial_device_enrollment import plan_device,create_records,enroll_device,EnrollmentError

class EnrollmentTests(unittest.TestCase):
    def setUp(self):
        self.seller="a"*32
        self.ident="b"*32
        self.key="c"*64
        self.records=plan_device("pro",self.key,self.seller,"cus_verified",self.ident,"02:01:02:03:04:05",1000)
        self.client=Mock()
        self.tx=Mock()
        self.rows={
          ("system","commercial_guard"):{"purpose":"iveplay-commercial","project":"iveplay-fbbac","database":"(default)","synthetic_data_only":False},
          ("commercial_wallets",self.seller):{"seller_id":self.seller,"environment":"production","currency":"BRL","available_cents":0,"reserved_cents":0,"revision":0},
          ("credit_wallets",self.seller):{"account_id":self.seller,"balance":0},
        }
        self.client.collection.side_effect=lambda col:Mock(**{"document.side_effect":lambda key:Mock(**{
            "get.return_value.to_dict.return_value":self.rows.get((col,key)),
            "get.return_value.exists":(col,key) in self.rows})})
        p=patch("commercial_device_enrollment.account_chain",return_value={self.seller:{"source":"commercial_bootstrap_v1"}})
        self.chain=p.start()
        self.addCleanup(p.stop)
    def write(self):
        create_records(self.client,self.tx,self.records,"iveplay-fbbac","(default)",1000)
    def test_no_free_entitlement_or_raw_key(self):
        device=self.records[0][2]
        self.assertIsNone(device["expires_at"])
        self.assertTrue(device["trial_restricted"])
        self.assertNotIn(self.key,str(self.records))
    def test_atomic_create_only(self):
        self.write()
        self.assertEqual(self.tx.create.call_count,4)
        self.tx.update.assert_not_called()
    def test_duplicate_identity_rejected(self):
        self.rows["installations",self.ident]={}
        with self.assertRaises(EnrollmentError):self.write()
        self.tx.create.assert_not_called()
    def test_synthetic_customer_rejected(self):
        with self.assertRaises(EnrollmentError):
            plan_device("pro",self.key,self.seller,"cus_fixture_fake",self.ident,"02:01:02:03:04:05",1000)
    def test_synthetic_seller_rejected(self):
        self.chain.return_value={self.seller:{"source":"hosted_panel_sandbox_login"}}
        with self.assertRaises(EnrollmentError):self.write()
        self.tx.create.assert_not_called()
    def test_missing_wallet_rejected(self):
        del self.rows["commercial_wallets",self.seller]
        with self.assertRaises(EnrollmentError):self.write()
        self.tx.create.assert_not_called()
    def test_disabled_before_database_access(self):
        with patch.dict("os.environ",{},clear=True),self.assertRaises(EnrollmentError):
            enroll_device(self.client,"pro",self.key,self.seller,"cus_verified",expected_tax_id="12345678901")
        self.client.transaction.assert_not_called()
