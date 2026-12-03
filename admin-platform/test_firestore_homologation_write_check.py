import unittest
from unittest.mock import Mock, patch
from firestore_homologation_write_check import check_write

class WriteCheckTests(unittest.TestCase):
    def test_no_authorization_no_write(self):
        client=Mock()
        with patch("firestore_homologation_write_check.verify_environment",return_value=("iveplay","(default)")), patch.dict("os.environ",{},clear=True):
            with self.assertRaises(RuntimeError):
                check_write(client)
        client.collection.assert_not_called()

    def test_marker_failure_no_write(self):
        client=Mock()
        with patch("firestore_homologation_write_check.verify_environment",return_value=("iveplay","(default)")), patch.dict("os.environ",{"IVEPLAY_HOMOLOGATION_WRITE_TEST":"yes"},clear=True), patch("firestore_homologation_write_check.verify_database",side_effect=RuntimeError("bad marker")):
            with self.assertRaises(RuntimeError):
                check_write(client)
        client.collection.assert_not_called()

    def test_success_cleans_up(self):
        client=Mock()
        doc=client.collection.return_value.document.return_value
        first=Mock()
        second=Mock(exists=False)
        first.to_dict.return_value={"purpose":"synthetic-write-check","nonce":"synthetic-id"}
        doc.get.side_effect=[first,second]
        with patch("firestore_homologation_write_check.verify_environment",return_value=("iveplay","(default)")), patch.dict("os.environ",{"IVEPLAY_HOMOLOGATION_WRITE_TEST":"yes"},clear=True), patch("firestore_homologation_write_check.verify_database"), patch("firestore_homologation_write_check.uuid.uuid4",return_value=Mock(hex="synthetic-id")):
            self.assertTrue(check_write(client))
        doc.create.assert_called_once()
        doc.delete.assert_called_once()
