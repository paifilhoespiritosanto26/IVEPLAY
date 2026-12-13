"""Unit tests for founder PRO grant; no Firebase connection required."""
import importlib
import unittest
from unittest.mock import MagicMock, patch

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
        importlib.reload(grant)
        # Reload replaces patched module symbols, so patch them again.
        self.ref_patch.stop()
        self.actor_patch.stop()
        self.ref_patch = patch.object(grant, "ref", side_effect=fake_ref)
        self.actor_patch = patch.object(
            grant, "session_actor",
            return_value=("founder", {"role": "super_admin", "parent_id": None}),
        )
        self.ref_patch.start()
        self.actor_patch.start()

    def test_authorized_founder(self):
        result = grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.assertEqual(result["status"], "authorized")
        self.tx.update.assert_called_once()
        self.tx.create.assert_called_once()

    def test_reseller_denied(self):
        with patch.object(grant, "session_actor", return_value=("seller", {"role": "ultra_master", "parent_id": "founder"})):
            with self.assertRaises(grant.AuthError):
                grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()

    def test_wrong_mac_denied(self):
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, "02:00:00:00:00:01")
        self.tx.update.assert_not_called()

    def test_paid_license_denied(self):
        self.docs[("installations", self.installation_id)]["license_kind"] = "paid"
        with self.assertRaises(grant.FounderGrantError):
            grant.grant_founder_pro_license(self.client, "token", self.installation_id, self.mac)
        self.tx.update.assert_not_called()


if __name__ == "__main__":
    unittest.main()
