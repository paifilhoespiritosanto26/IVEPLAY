import sys
import unittest
from unittest.mock import patch

import founder_license_operator as operator


class FounderLicenseOperatorTests(unittest.TestCase):
    def test_default_dry_run_never_creates_firestore_client(self):
        args = ["operator", "--project", "demo-iveplay", "--installation-id", "a" * 32,
                "--mac", "02:11:22:33:44:55"]
        with patch.object(sys, "argv", args), patch.object(operator.firestore, "Client") as client:
            operator.main()
            client.assert_not_called()

    def test_execute_requires_explicit_opt_in_before_database_access(self):
        args = ["operator", "--project", "iveplay", "--installation-id", "a" * 32,
                "--mac", "02:11:22:33:44:55", "--execute"]
        with patch.object(sys, "argv", args), patch.dict(operator.os.environ, {}, clear=True), \
                patch("builtins.input", return_value="GRANT " + "a" * 32 + " 02:11:22:33:44:55"), \
                patch.object(operator.firestore, "Client") as client:
            with self.assertRaises(SystemExit):
                operator.main()
            client.assert_not_called()

    def test_invalid_installation_id_rejected(self):
        args = ["operator", "--project", "iveplay", "--installation-id", "invalid",
                "--mac", "02:11:22:33:44:55", "--execute"]
        with patch.object(sys, "argv", args), patch.object(operator.firestore, "Client") as client:
            with self.assertRaises(SystemExit):
                operator.main()
            client.assert_not_called()


if __name__ == "__main__":
    unittest.main()
