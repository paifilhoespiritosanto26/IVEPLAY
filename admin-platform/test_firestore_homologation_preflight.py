import unittest
from unittest.mock import Mock, patch
from firestore_homologation_preflight import verify_environment, verify_database

class PreflightTests(unittest.TestCase):
    def test_missing_configuration(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(RuntimeError):
                verify_environment()

    def test_explicit_configuration(self):
        env={"IVEPLAY_HOMOLOGATION_PROJECT":"iveplay-test-only","IVEPLAY_HOMOLOGATION_DATABASE":"(default)","IVEPLAY_HOMOLOGATION_CONFIRMED":"yes"}
        with patch.dict("os.environ",env,clear=True):
            self.assertEqual(verify_environment(),("iveplay-test-only","(default)"))
        with patch.dict("os.environ",{**env,"FIRESTORE_EMULATOR_HOST":"localhost:8080"},clear=True):
            with self.assertRaises(RuntimeError):
                verify_environment()

    def test_marker(self):
        client=Mock()
        client.project="iveplay-test-only"
        marker=client.collection.return_value.document.return_value.get.return_value
        marker.to_dict.return_value=None
        with self.assertRaises(RuntimeError):
            verify_database(client,client.project,"(default)")
        marker.to_dict.return_value={"purpose":"iveplay-homologation","project":client.project,"database":"(default)","synthetic_data_only":True}
        verify_database(client,client.project,"(default)")
        with self.assertRaises(RuntimeError):
            verify_database(client,"different-project","(default)")
