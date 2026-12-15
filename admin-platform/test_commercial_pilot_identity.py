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


    def test_admission_plan_keeps_identity_but_never_license(self):
        from commercial_device_enrollment import _plan_identity
        rows=_plan_identity("pro",self.hashed,"d"*32,"cus_verified",self.ident,self.mac,1000)
        row=rows[0][2]
        self.assertEqual((row["id"],row["mac"],row["key_hash"]),(self.ident,self.mac,self.hashed))
        self.assertEqual(row["owner_id"],"d"*32)
        self.assertIsNone(row["expires_at"])
        self.assertIsNone(row["trial_started_at"])
        self.assertEqual(row["license_kind"],"unknown")
        self.assertTrue(row["trial_restricted"])
        self.assertNotIn("founder_authorized_at",row)
        self.assertEqual(len(rows),4)

    def test_pilot_admission_disabled_before_external_access(self):
        from commercial_device_enrollment import admit_verified_pilot,EnrollmentError
        dest=Mock()
        with patch.dict("os.environ",{"IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED":"yes"},clear=True):
            with self.assertRaises(EnrollmentError):
                admit_verified_pilot(self.db,dest,self.mac,"fundador","cus_verified",
                                     expected_tax_id="12345678901")
        dest.collection.assert_not_called()

    def test_pilot_admission_refuses_changed_source(self):
        from commercial_device_enrollment import admit_verified_pilot,EnrollmentError
        dest=Mock()
        flags=dict(self.env,IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED="yes",
                   IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED="yes")
        with patch.dict("os.environ",flags,clear=True),patch(
                "commercial_device_enrollment.verify_commercial_configuration",
                return_value=("iveplay-fbbac","(default)")),patch(
                "commercial_device_enrollment.resolve_founder",return_value="d"*32),patch(
                "commercial_pilot_identity._read_verified_identity",
                side_effect=[(self.ident,self.mac,self.hashed),(self.ident,self.mac,"e"*64)]),patch(
                "commercial_customer_verification.verify_customer",return_value="cus_verified"):
            with self.assertRaises(EnrollmentError):
                admit_verified_pilot(self.db,dest,self.mac,"fundador","cus_verified",
                                     expected_tax_id="12345678901")
        dest.transaction.assert_not_called()

    def test_pilot_admission_creates_only_inactive_destination_plan(self):
        from commercial_device_enrollment import admit_verified_pilot
        from firestore_auth import username_key
        dest=Mock()
        seller="d"*32
        tx=dest.transaction.return_value
        dest.collection.side_effect=lambda col:Mock(**{"document.side_effect":lambda key:Mock(**{
            "get.return_value.to_dict.return_value":{"account_id":seller} if (col,key) in (
                ("system","super_admin"),("usernames",username_key("fundador"))) else None})})
        flags=dict(self.env,IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED="yes",
                   IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED="yes")
        with patch.dict("os.environ",flags,clear=True),patch(
                "commercial_device_enrollment.verify_commercial_configuration",
                return_value=("iveplay-fbbac","(default)")),patch(
                "commercial_device_enrollment.resolve_founder",return_value=seller),patch(
                "commercial_customer_verification.verify_customer",return_value="cus_verified") as verify,patch(
                "commercial_device_enrollment.create_records") as create:
            result=admit_verified_pilot(self.db,dest,self.mac,"fundador","cus_verified",
                                       expected_tax_id="12345678901")
            verify.assert_called_once_with("cus_verified","12345678901")
        self.assertEqual(result,{"status":"admitted","app":"pro","active":False})
        args=create.call_args.args
        self.assertIs(args[0],dest)
        self.assertIs(args[1],tx)
        self.assertIsNone(args[2][0][2]["expires_at"])
        self.assertEqual(args[2][0][2]["key_hash"],self.hashed)
        self.assertEqual(args[2][0][2]["owner_id"],seller)


    def test_admission_cli_cancel_does_not_connect(self):
        from commercial_pilot_identity import admission_main
        env=dict(self.env,IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED="yes",
                 IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED="yes")
        with patch.dict("os.environ",env,clear=True),patch(
                "builtins.input",side_effect=["fundador",self.mac,"cancelar"]),patch(
                "commercial_pilot_identity.getpass.getpass",side_effect=["cus_verified","12345678901"]),patch(
                "commercial_pilot_identity._open_source") as src,patch(
                "mac_commercial_client.create_commercial_client") as dst:
            admission_main()
            src.assert_not_called()
            dst.assert_not_called()

    def test_admission_cli_closes_clients_without_disclosing_identity(self):
        from commercial_pilot_identity import admission_main
        env=dict(self.env,IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED="yes",
                 IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED="yes")
        dest=Mock()
        with patch.dict("os.environ",env,clear=True),patch(
                "builtins.input",side_effect=["fundador",self.mac,"VINCULAR PRO SEM LICENCA"]),patch(
                "commercial_pilot_identity.getpass.getpass",side_effect=["cus_verified","12345678901"]),patch(
                "commercial_pilot_identity._open_source",return_value=self.db),patch(
                "mac_commercial_client.create_commercial_client",return_value=dest),patch(
                "commercial_device_enrollment.admit_verified_pilot",return_value={"status":"admitted","app":"pro","active":False}) as admit,patch(
                "builtins.print") as output:
            admission_main()
            admit.assert_called_once_with(self.db,dest,self.mac,"fundador","cus_verified",expected_tax_id="12345678901")
            output.assert_called_once_with("admitted_inactive")
        dest.close.assert_called_once()
        self.db.close.assert_called_once()

    def test_admission_cli_refuses_live_charge_flag(self):
        from commercial_pilot_identity import admission_main
        from commercial_device_enrollment import EnrollmentError
        env=dict(self.env,IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED="yes",
                 IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED="yes",
                 IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED="yes")
        with patch.dict("os.environ",env,clear=True),patch("builtins.input") as ask:
            with self.assertRaises(EnrollmentError):
                admission_main()
            ask.assert_not_called()
