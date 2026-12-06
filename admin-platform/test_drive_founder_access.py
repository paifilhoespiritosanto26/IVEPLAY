import unittest
from unittest.mock import MagicMock, patch
import firestore_auth as auth
from drive_founder_access import require_drive_founder

class DriveFounderAccessTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.tx = MagicMock()
        self.root = self.client.collection.return_value.document.return_value
        self.root.get.return_value.to_dict.return_value = {"account_id": "founder"}

    def test_founder_allowed(self):
        with patch("drive_founder_access.auth.session_actor", return_value=("founder", {"role": "super_admin", "parent_id": None})):
            self.assertEqual(require_drive_founder(self.client, self.tx, "session", 100), "founder")

    def test_resellers_denied(self):
        for role in ("chef_master", "ultra_master", "master_revenda", "client", None):
            with self.subTest(role=role):
                with patch("drive_founder_access.auth.session_actor", return_value=("founder", {"role": role})):
                    with self.assertRaises(auth.AuthError):
                        require_drive_founder(self.client, self.tx, "session", 100)
        self.root.get.assert_not_called()

    def test_wrong_root_denied(self):
        with patch("drive_founder_access.auth.session_actor", return_value=("other", {"role": "super_admin"})):
            with self.assertRaises(auth.AuthError):
                require_drive_founder(self.client, self.tx, "session", 100)

    def test_invalid_session_denied(self):
        with patch("drive_founder_access.auth.session_actor", side_effect=auth.AuthError("Expired session")):
            with self.assertRaises(auth.AuthError):
                require_drive_founder(self.client, self.tx, "expired", 100)
        self.root.get.assert_not_called()
