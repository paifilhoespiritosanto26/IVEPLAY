import unittest
from firestore_auth import username_key
from unittest.mock import Mock,patch
from commercial_device_enrollment import plan_device,create_records,enroll_device,EnrollmentError,resolve_founder,operator_guard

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


    def test_resolve_actual_founder(self):
        self.rows["system","super_admin"]={"account_id":self.seller}
        self.rows["usernames",username_key("fundador")]={"account_id":self.seller}
        self.chain.return_value={self.seller:dict(id=self.seller,role="super_admin",
                                  source="commercial_bootstrap_v1",parent_id=None)}
        with patch("commercial_device_enrollment.verify_commercial_configuration",
                   return_value=("iveplay-fbbac","(default)")),patch(
                       "commercial_device_enrollment.firestore.transactional",lambda fn:fn):
            self.assertEqual(resolve_founder(self.client,"fundador"),self.seller)
            self.rows["usernames",username_key("fundador")]={"account_id":"b"*32}
            with self.assertRaises(EnrollmentError):
                resolve_founder(self.client,"fundador")
        self.tx.create.assert_not_called()

    def test_operator_requires_isolation(self):
        env={"IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED":"yes"}
        with patch.dict("os.environ",env,clear=True):
            operator_guard()
        for flag in ("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED",
                     "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED",
                     "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED"):
            with patch.dict("os.environ",dict(env,**{flag:"yes"}),clear=True):
                with self.assertRaises(EnrollmentError):
                    operator_guard()

    def test_cli_cancel_never_opens_database(self):
        with patch.dict("os.environ",{"IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED":"yes"},clear=True),patch(
                "builtins.input",side_effect=["fundador","pro","cancelar"]),patch(
                "commercial_device_enrollment.getpass.getpass",side_effect=[self.key,"cus_verified","12345678901"]),patch(
                "mac_commercial_client.create_commercial_client") as connect:
            from commercial_device_enrollment import main
            main()
            connect.assert_not_called()
