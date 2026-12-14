import os
import unittest
from unittest.mock import Mock, patch
from mac_commercial_connection_check import (
    check_commercial_connection, PROJECT, DATABASE, ACCOUNT,
)


class CommercialConnectionCheckTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT":PROJECT,
            "IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE":DATABASE,
            "IVEPLAY_COMMERCIAL_SERVICE_ACCOUNT":ACCOUNT,
            "IVEPLAY_COMMERCIAL_MAC_ENABLED":"no",
        }
        self.cred=Mock(project_id=PROJECT,service_account_email=ACCOUNT)
        self.db=Mock(project=PROJECT)
        self.db._database_string=f"projects/{PROJECT}/databases/{DATABASE}"
        self.marker=Mock()
        self.marker.to_dict.return_value=dict(purpose="iveplay-commercial",
            project=PROJECT,database=DATABASE,synthetic_data_only=False)
        self.synthetic=Mock(exists=False)
        def doc(name):
            ref=Mock()
            ref.get.return_value={"commercial_guard":self.marker,
                                  "homologation_guard":self.synthetic}[name]
            return ref
        self.db.collection.return_value.document.side_effect=doc
        self.load=Mock(return_value=self.cred)
        self.make=Mock(return_value=self.db)
        for p in (patch.dict(os.environ,self.env,clear=True),
                  patch("mac_commercial_connection_check.service_account.Credentials.from_service_account_file",self.load),
                  patch("mac_commercial_connection_check.firestore.Client",self.make)):
            p.start()
            self.addCleanup(p.stop)

    def test_read_only_while_commercial_disabled(self):
        self.assertEqual(check_commercial_connection(),"verified")
        self.make.assert_called_once_with(project=PROJECT,database=DATABASE,credentials=self.cred)
        self.db.close.assert_called_once()
        self.db.transaction.assert_not_called()

    def test_original_project_and_disabled_never_open_credentials(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT":"iveplay"}):
            self.assertEqual(check_commercial_connection(),"configuration_mismatch")
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_CONNECTION_CHECK_ENABLED":"no"}):
            self.assertEqual(check_commercial_connection(),"disabled")
        self.load.assert_not_called()

    def test_wrong_credentials_never_open_database(self):
        self.cred.service_account_email="different@example.com"
        self.assertEqual(check_commercial_connection(),"credential_mismatch")
        self.make.assert_not_called()

    def test_missing_guard_fails_and_closes(self):
        self.marker.to_dict.return_value=None
        self.assertEqual(check_commercial_connection(),"guard_mismatch")
        self.db.close.assert_called_once()

    def test_unavailable_database_is_nonfatal(self):
        self.db.collection.side_effect=RuntimeError("connection unavailable")
        self.assertEqual(check_commercial_connection(),"failed")
        self.db.close.assert_called_once()
