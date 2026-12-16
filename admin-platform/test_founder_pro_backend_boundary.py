"""Ten additional negative-path checks against the real backend import boundary."""
import unittest
from unittest.mock import MagicMock, patch
import firestore_founder_pro_grant as grant


class FounderProBackendBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.tx = self.client.transaction.return_value
        self.ident = "a" * 32
        self.mac = "02:CC:13:F9:99:BE"
        self.rows = {
            ("system", "super_admin"): {"account_id": "founder"},
            ("installations", self.ident): {
                "app": "pro", "mac": self.mac, "owner_id": None,
                "license_kind": "unknown", "expires_at": None,
            },
        }

        def fake_ref(client, collection, ident):
            doc = MagicMock()
            row = self.rows.get((collection, ident))
            doc.get.return_value.to_dict.return_value = row
            doc.get.return_value.exists = row is not None
            return doc

        for target, kwargs in (
            (patch.object(grant, "ref", side_effect=fake_ref), {}),
            (patch.object(grant, "session_actor", return_value=(
                "founder", {"role": "super_admin", "parent_id": None})), {}),
            (patch.object(grant.firestore, "transactional", lambda fn: fn), {}),
        ):
            target.start()
            self.addCleanup(target.stop)

    def denied(self):
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.ident, self.mac)
        self.tx.update.assert_not_called()
        self.tx.create.assert_not_called()

    def test_01_original_app_denied(self):
        self.rows[("installations", self.ident)]["app"] = "original"
        self.denied()

    def test_02_owner_assigned_denied(self):
        self.rows[("installations", self.ident)]["owner_id"] = "seller"
        self.denied()

    def test_03_retired_denied(self):
        self.rows[("installations", self.ident)]["retired"] = True
        self.denied()

    def test_04_archived_denied(self):
        self.rows[("installations", self.ident)]["archived_at"] = 1234
        self.denied()

    def test_05_recovery_pending_denied(self):
        self.rows[("installations", self.ident)]["recovery_pending"] = True
        self.denied()

    def test_06_active_expiry_denied(self):
        self.rows[("installations", self.ident)]["expires_at"] = 9999999999
        self.denied()

    def test_06b_string_expiry_denied_without_writes(self):
        self.rows[("installations", self.ident)]["expires_at"] = "2026-12-13"
        self.denied()

    def test_06c_timestamp_expiry_denied_without_writes(self):
        from datetime import datetime, timezone
        self.rows[("installations", self.ident)]["expires_at"] = datetime.now(timezone.utc)
        self.denied()

    def test_06d_boolean_expiry_denied_without_writes(self):
        self.rows[("installations", self.ident)]["expires_at"] = True
        self.denied()

    def test_07_existing_audit_denied(self):
        self.rows[("founder_license_audit", self.ident)] = {"action": "prior"}
        self.denied()

    def test_08_non_hex_installation_denied(self):
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", "z" * 32, self.mac)
        self.tx.update.assert_not_called()

    def test_09_invalid_mac_format_denied(self):
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.ident, "02:xx:13:F9:99:BE")
        self.tx.update.assert_not_called()

    def test_10_future_founder_timestamp_denied(self):
        self.rows[("installations", self.ident)].update(
            license_kind="founder_permanent",
            founder_authorization_source="admin_verified_v1",
            founder_authorized_at=9999999999,
        )
        self.rows[("system", "founder_pro_permanent_grant_v1")] = {
            "installation_id": self.ident, "actor_id": "founder"
        }
        self.denied()


if __name__ == "__main__":
    unittest.main()
