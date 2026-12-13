"""Cross-module founder authorization and device-state contract tests.

These use the actual device state evaluator with transaction mocks; no Firebase writes.
"""
import time
import unittest
from unittest.mock import MagicMock, patch
import firestore_devices as devices
import firestore_founder_pro_grant as grant


class FounderDeviceStateIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.installation = "a" * 32
        self.mac = "02:CC:13:F9:99:BE"
        self.row = {
            "app": "pro", "mac": self.mac, "owner_id": None,
            "blocked": False, "trial_restricted": True,
            "trial_started_at": None, "expires_at": None,
            "license_kind": "unknown",
        }
        self.rows = {
            ("system", "super_admin"): {"account_id": "founder"},
            ("installations", self.installation): self.row,
        }
        self.client = MagicMock()
        self.tx = self.client.transaction.return_value

        def fake_ref(client, collection, ident):
            doc = MagicMock()
            data = self.rows.get((collection, ident))
            doc.get.return_value.to_dict.return_value = data
            doc.get.return_value.exists = data is not None
            doc.path = collection + "/" + ident
            return doc

        for p in (
            patch.object(grant, "ref", side_effect=fake_ref),
            patch.object(grant, "session_actor", return_value=("founder", {"role": "super_admin", "parent_id": None})),
            patch.object(grant.firestore, "transactional", lambda fn: fn),
            patch.object(grant.time, "time", return_value=self.now),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_01_before_grant_inactive(self):
        self.assertFalse(devices.state(self.row, self.now)["active"])

    def test_02_grant_writes_required_fields(self):
        self.assertEqual(grant.grant_founder_pro_license(self.client, "session", self.installation, self.mac)["status"], "authorized")
        self.tx.update.assert_called_once()
        changes = self.tx.update.call_args.args[1]
        self.assertEqual(changes["license_kind"], "founder_permanent")
        self.assertIsNone(changes["expires_at"])
        self.assertEqual(changes["founder_authorization_source"], "admin_verified_v1")

    def test_03_device_state_after_grant(self):
        grant.grant_founder_pro_license(self.client, "session", self.installation, self.mac)
        changes = self.tx.update.call_args.args[1]
        status = devices.state({**self.row, **changes}, self.now)
        self.assertTrue(status["active"])
        self.assertEqual(status["license_kind"], "founder_permanent")

    def test_04_trial_restricted_does_not_block_founder(self):
        grant.grant_founder_pro_license(self.client, "session", self.installation, self.mac)
        status = devices.state({**self.row, **self.tx.update.call_args.args[1]}, self.now)
        self.assertTrue(status["active"])
        self.assertFalse(status["trial_available"])

    def test_05_founder_expiry_remains_unlimited(self):
        grant.grant_founder_pro_license(self.client, "session", self.installation, self.mac)
        status = devices.state({**self.row, **self.tx.update.call_args.args[1]}, self.now + 3650 * 86400)
        self.assertTrue(status["active"])
        self.assertIsNone(status["expires_at"])

    def test_06_wrong_app_never_active(self):
        row = {**self.row, "app": "original", "license_kind": "founder_permanent",
               "founder_authorized_at": self.now, "founder_authorization_source": "admin_verified_v1"}
        self.assertFalse(devices.state(row, self.now)["active"])

    def test_07_missing_audit_marker_never_active(self):
        row = {**self.row, "license_kind": "founder_permanent", "founder_authorized_at": self.now}
        self.assertFalse(devices.state(row, self.now)["active"])

    def test_08_blocked_founder_inactive(self):
        row = {**self.row, "license_kind": "founder_permanent", "founder_authorized_at": self.now,
               "founder_authorization_source": "admin_verified_v1", "blocked": True}
        self.assertFalse(devices.state(row, self.now)["active"])

    def test_09_founder_with_expiry_inactive(self):
        row = {**self.row, "license_kind": "founder_permanent", "founder_authorized_at": self.now,
               "founder_authorization_source": "admin_verified_v1", "expires_at": self.now + 86400}
        self.assertFalse(devices.state(row, self.now)["active"])

    def test_10_future_authorization_inactive(self):
        row = {**self.row, "license_kind": "founder_permanent", "founder_authorized_at": self.now + 1,
               "founder_authorization_source": "admin_verified_v1"}
        self.assertFalse(devices.state(row, self.now)["active"])


if __name__ == "__main__":
    unittest.main()
