import os
import unittest
from unittest.mock import Mock, patch
from mac_commercial_client import create_commercial_client


class CommercialClientTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "IVEPLAY_COMMERCIAL_MAC_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT":"iveplay",
            "IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE":"commercial",
            "IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT":"iveplay-commercial@iveplay.iam.gserviceaccount.com",
            "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT":"production",
        }
        self.credential = Mock(project_id="iveplay",
            service_account_email=self.env["IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT"])
        self.client = Mock()
        for p in (
            patch.dict(os.environ,self.env,clear=True),
            patch("mac_commercial_client.service_account.Credentials.from_service_account_file",return_value=self.credential),
            patch("mac_commercial_client.firestore.Client",return_value=self.client),
            patch("mac_commercial_client.verify_commercial_configuration"),
        ):
            m=p.start()
            self.addCleanup(p.stop)
            if getattr(m,"_mock_name",None)=="from_service_account_file":
                self.load=m
            elif getattr(m,"_mock_name",None)=="Client":
                self.make=m
            elif getattr(m,"_mock_name",None)=="verify_commercial_configuration":
                self.verify=m

    def test_separate_credential_and_named_database(self):
        self.assertIs(create_commercial_client(),self.client)
        self.load.assert_called_once_with("/etc/secrets/iveplay-commercial-firestore.json")
        self.make.assert_called_once_with(project="iveplay",database="commercial",credentials=self.credential)

    def test_disabled_or_default_database_never_load_credentials(self):
        for key,value in (
            ("IVEPLAY_COMMERCIAL_MAC_ENABLED","no"),
            ("FIRESTORE_EMULATOR_HOST","localhost:8080"),
            ("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE","(default)"),
            ("IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT","iveplay-render@iveplay.iam.gserviceaccount.com"),
        ):
            with self.subTest(key=key),patch.dict(os.environ,{key:value}),self.assertRaises(RuntimeError):
                create_commercial_client()
        self.load.assert_not_called()

    def test_free_commercial_project_uses_its_own_default_database(self):
        email="iveplay-commercial@iveplay-fbbac.iam.gserviceaccount.com"
        self.credential.project_id="iveplay-fbbac"
        self.credential.service_account_email=email
        with patch.dict(os.environ,{
            "IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT":"iveplay-fbbac",
            "IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE":"(default)",
            "IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT":email,
        }):
            self.assertIs(create_commercial_client(),self.client)
        self.make.assert_called_once_with(project="iveplay-fbbac",database="(default)",
                                          credentials=self.credential)

    def test_wrong_credential_never_opens_database(self):
        self.credential.service_account_email="other@iveplay.iam.gserviceaccount.com"
        with self.assertRaises(RuntimeError):
            create_commercial_client()
        self.make.assert_not_called()

    def test_guard_failure_closes_client(self):
        self.verify.side_effect=RuntimeError("invalid guard")
        with self.assertRaises(RuntimeError):
            create_commercial_client()
        self.client.close.assert_called_once()
