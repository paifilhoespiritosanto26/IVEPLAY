"""Unit tests for founder PRO grant; no Firebase connection required."""
import unittest
from unittest.mock import MagicMock, patch
import sys
import types

# This branch carries the isolated grant module but not the full backend.
# Stub only the import boundary; never claim this tests live authentication.
auth_stub = types.ModuleType('firestore_auth')
auth_stub.ref = lambda *args: None
auth_stub.session_actor = lambda *args: None
auth_stub.AuthError = type('AuthError', (Exception,), {})
sys.modules.setdefault('firestore_auth', auth_stub)

import firestore_founder_pro_grant as grant


class FounderProGrantTests(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.tx = self.client.transaction.return_value
        self.installation_id = "a" * 32
        self.mac = "02:CC:13:F9:99:BE"
        self.docs = {}
        self.docs[("system", "super_admin")] = {"account_id": "founder"}
        self.docs[("installations", self.installation_id)] = {
            "app": "pro", "mac": self.mac, "owner_id": None,
            "blocked": False, "retired": False, "recovery_pending": False,
            "license_kind": "unknown", "expires_at": None,
        }

        def fake_ref(client, collection, ident):
            doc = MagicMock()
            row = self.docs.get((collection, ident))
            doc.get.return_value.to_dict.return_value = row
            doc.get.return_value.exists = row is not None
            return doc

        self.ref_patch = patch.object(grant, "ref", side_effect=fake_ref)
        self.actor_patch = patch.object(
            grant, "session_actor",
            return_value=("founder", {"role": "super_admin", "parent_id": None}),
        )
        self.ref_patch.start()
        self.actor_patch.start()
        self.addCleanup(self.ref_patch.stop)
        self.addCleanup(self.actor_patch.stop)
        # The transactional decorator is a Firestore wrapper; test its
        # inner business logic without a live Firestore transaction.
        self.transactional_patch = patch.object(grant.firestore, "transactional", lambda fn: fn)
        self.transactional_patch.start()
        self.addCleanup(self.transactional_patch.stop)

    def test_authorized_founder(self):
        result = grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.assertEqual(result["status"], "authorized")
        self.tx.update.assert_called_once()
        self.assertEqual(self.tx.create.call_count, 2)

    def test_reseller_denied(self):
        with patch.object(grant, "session_actor", return_value=("seller", {"role": "ultra_master", "parent_id": "founder"})):
            with self.assertRaises(grant.AuthError):
                grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_wrong_mac_denied(self):
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, "02:00:00:00:00:01")
        self.tx.update.assert_not_called()

    def test_second_founder_grant_denied(self):
        self.docs[("system", "founder_pro_permanent_grant_v1")] = {
            "installation_id": "b" * 32, "actor_id": "founder"
        }
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_prior_trial_denied(self):
        self.docs[("installations", self.installation_id)]["trial_started_at"] = 1234
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_blocked_device_denied(self):
        self.docs[("installations", self.installation_id)]["blocked"] = True
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_wrong_root_denied(self):
        self.docs[("system", "super_admin")]["account_id"] = "other"
        with self.assertRaises(grant.AuthError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_existing_founder_grant_without_guard_denied(self):
        row = self.docs[("installations", self.installation_id)]
        row.update(license_kind="founder_permanent",
                   founder_authorization_source="admin_verified_v1",
                   founder_authorized_at=1234)
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_existing_founder_grant_with_guard_is_idempotent(self):
        row = self.docs[("installations", self.installation_id)]
        row.update(license_kind="founder_permanent",
                   founder_authorization_source="admin_verified_v1",
                   founder_authorized_at=1234)
        self.docs[("system", "founder_pro_permanent_grant_v1")] = {
            "installation_id": self.installation_id, "actor_id": "founder"
        }
        result = grant.grant_founder_pro_license(
            self.client, "token", self.installation_id, self.mac)
        self.assertEqual(result["status"], "already_authorized")
        self.tx.update.assert_not_called()

    def test_paid_license_denied(self):
        self.docs[("installations", self.installation_id)]["license_kind"] = "paid"
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()


if __name__ == "__main__":
    unittest.main()
