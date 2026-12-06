import unittest
from unittest.mock import MagicMock, patch
from cryptography.fernet import Fernet, InvalidToken
from drive_token_vault import DriveTokenVault

class DriveTokenVaultTests(unittest.TestCase):
    def setUp(self):
        self.key = Fernet.generate_key().decode("ascii")
        self.db = MagicMock()
        self.doc = self.db.collection.return_value.document.return_value

    def test_encrypted_round_trip(self):
        with patch.dict("os.environ", {"DRIVE_TOKEN_ENCRYPTION_KEY": self.key}):
            vault = DriveTokenVault(self.db)
            vault.save_refresh_token("example-refresh-token")
            saved = self.doc.set.call_args.args[0]
            self.assertNotIn("example-refresh-token", str(saved))
            self.doc.get.return_value.exists = True
            self.doc.get.return_value.to_dict.return_value = saved
            self.assertEqual(vault.load_refresh_token(), "example-refresh-token")

    def test_missing_and_invalid_token(self):
        with patch.dict("os.environ", {"DRIVE_TOKEN_ENCRYPTION_KEY": self.key}):
            vault = DriveTokenVault(self.db)
            self.doc.get.return_value.exists = False
            self.assertIsNone(vault.load_refresh_token())
            for value in (None, "", "x" * 16385):
                with self.assertRaises(ValueError):
                    vault.save_refresh_token(value)
            self.doc.set.assert_not_called()

    def test_wrong_key_rejects_ciphertext(self):
        ciphertext = Fernet(self.key.encode()).encrypt(b"example").decode()
        with patch.dict("os.environ", {"DRIVE_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode()}):
            vault = DriveTokenVault(self.db)
            self.doc.get.return_value.exists = True
            self.doc.get.return_value.to_dict.return_value = {"encrypted_refresh_token": ciphertext}
            with self.assertRaises(InvalidToken):
                vault.load_refresh_token()
