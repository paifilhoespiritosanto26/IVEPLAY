import unittest
from unittest.mock import Mock,patch
from commercial_pilot_identity import assess_identity,PilotIdentityError
from firestore_devices import digest

class PilotIdentityTests(unittest.TestCase):
    def setUp(self):
        self.ident="a"*32
        self.owner="b"*32
        self.hashed="c"*64
        self.mac="02:01:02:03:04:05"
        self.env={"IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED":"yes",
                  "IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID":self.ident}
        self.db=Mock(project="iveplay",_database_string="projects/iveplay/databases/(default)")
        self.tx=self.db.transaction.return_value
        self.rows={
            ("system","homologation_guard"):{"purpose":"iveplay-homologation","project":"iveplay",
                       "database":"(default)","synthetic_data_only":True},
            ("system","super_admin"):{"account_id":self.owner},
            ("accounts",self.owner):{"role":"super_admin","status":"active","parent_id":None},
            ("installations",self.ident):dict(id=self.ident,app="pro",mac=self.mac,key_hash=self.hashed,
                owner_id=self.owner,blocked=False,license_kind="paid",expires_at=99999999),
            ("device_keys",digest("pro:"+self.hashed)):{"id":self.ident},
            ("device_macs",digest("pro:"+self.mac)):{"id":self.ident},
        }
        self.db.collection.side_effect=lambda col:Mock(**{"document.side_effect":lambda key:Mock(**{
            "get.return_value.to_dict.return_value":self.rows.get((col,key)),
            "get.return_value.exists":(col,key) in self.rows})})
        p=patch("commercial_pilot_identity.firestore.transactional",lambda fn:fn)
        p.start()
        self.addCleanup(p.stop)
    def assess(self,mac=None,env=None):
        return assess_identity(self.db,self.mac if mac is None else mac,env=self.env if env is None else env)
    def tearDown(self):
        self.tx.create.assert_not_called()
        self.tx.update.assert_not_called()
        self.tx.set.assert_not_called()
        self.tx.delete.assert_not_called()
    def test_only_identity_result_no_license_or_secret(self):
        self.assertEqual(self.assess(),dict(status="identity_verified",app="pro",
            mac_preservation_possible=True,license_transfer=False))
    def test_wrong_mac_and_scope_rejected(self):
        with self.assertRaises(PilotIdentityError):self.assess(mac="02:01:02:03:04:06")
        with self.assertRaises(PilotIdentityError):self.assess(env={})
    def test_revoked_or_mismatched_index_rejected(self):
        self.rows["device_keys",digest("pro:"+self.hashed)]={"id":self.ident,"revoked":True}
        with self.assertRaises(PilotIdentityError):self.assess()
    def test_wrong_owner_or_blocked_rejected(self):
        row=self.rows["installations",self.ident]
        row["owner_id"]="d"*32
        with self.assertRaises(PilotIdentityError):self.assess()
        row["owner_id"]=self.owner
        row["blocked"]=True
        with self.assertRaises(PilotIdentityError):self.assess()
    def test_commercial_guard_rejected(self):
        self.rows["system","commercial_guard"]={}
        with self.assertRaises(PilotIdentityError):self.assess()

    def test_cli_disabled_before_input(self):
        from commercial_pilot_identity import main
        with patch.dict("os.environ",{},clear=True),patch("builtins.input") as ask:
            with self.assertRaises(PilotIdentityError):main()
            ask.assert_not_called()

    def test_cli_uses_only_homologation_client_and_closes(self):
        from commercial_pilot_identity import main
        creds=Mock(project_id="iveplay",service_account_email="iveplay-render@iveplay.iam.gserviceaccount.com")
        with patch.dict("os.environ",self.env,clear=True),patch(
                "firestore_homologation_preflight.verify_environment",return_value=("iveplay","(default)")),patch(
                "google.oauth2.service_account.Credentials.from_service_account_file",return_value=creds),patch(
                "commercial_pilot_identity.firestore.Client",return_value=self.db) as factory,patch(
                "builtins.input",return_value=self.mac),patch("builtins.print") as output:
            main()
            factory.assert_called_once_with(project="iveplay",database="(default)",credentials=creds)
            output.assert_called_once_with("identity_verified")
            self.db.close.assert_called_once()
