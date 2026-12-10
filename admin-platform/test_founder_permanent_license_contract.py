"""Regression tests for founder-only permanent device licenses.

These are intentionally red until the authenticated grant/revoke flow is implemented.
Do not enable a license by matching the public MAC alone.
"""
import unittest

from firestore_devices import state


class FounderPermanentLicenseContractTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.base = {
            "app": "pro",
            "mac": "02:69:E2:51:8C:81",
            "blocked": False,
            "trial_started_at": self.now - 4 * 86400,
            "expires_at": self.now - 86400,
            "license_kind": "trial",
        }

    def test_expired_founder_trial_without_grant_stays_expired(self):
        result = state(self.base, self.now)
        self.assertFalse(result["active"])

    def test_mac_alone_never_grants_founder_access(self):
        result = state({**self.base, "license_kind": "founder_permanent"}, self.now)
        self.assertFalse(result["active"])

    def test_authenticated_founder_grant_works_after_trial_expiry(self):
        device = {
            **self.base,
            "license_kind": "founder_permanent",
            "founder_grant": {
                "authorized": True,
                "founder_id": "founder-account-verified",
                "installation_id": "a" * 32,
                "granted_at": self.now - 100,
                "revoked_at": None,
            },
            "id": "a" * 32,
        }
        result = state(device, self.now)
        self.assertTrue(result["active"])
        self.assertEqual(result["license_kind"], "founder_permanent")
        self.assertFalse(result["trial_available"])

    def test_grant_for_different_installation_denies_access(self):
        device = {
            **self.base,
            "id": "b" * 32,
            "license_kind": "founder_permanent",
            "founder_grant": {
                "authorized": True,
                "founder_id": "founder-account-verified",
                "installation_id": "a" * 32,
                "granted_at": self.now - 100,
                "revoked_at": None,
            },
        }
        self.assertFalse(state(device, self.now)["active"])

    def test_founder_grant_with_future_timestamp_denies_access(self):
        device = {
            **self.base,
            "id": "a" * 32,
            "license_kind": "founder_permanent",
            "founder_grant": {
                "authorized": True,
                "founder_id": "founder-account-verified",
                "installation_id": "a" * 32,
                "granted_at": self.now + 100,
                "revoked_at": None,
            },
        }
        self.assertFalse(state(device, self.now)["active"])

    def test_archived_or_recovery_pending_founder_device_denies_access(self):
        valid = {
            **self.base,
            "id": "a" * 32,
            "license_kind": "founder_permanent",
            "founder_grant": {
                "authorized": True,
                "founder_id": "founder-account-verified",
                "installation_id": "a" * 32,
                "granted_at": self.now - 100,
                "revoked_at": None,
            },
        }
        self.assertFalse(state({**valid, "archived_at": self.now - 1}, self.now)["active"])
        self.assertFalse(state({**valid, "recovery_pending": True}, self.now)["active"])
        self.assertFalse(state({**valid, "retired": True}, self.now)["active"])

    def test_revoked_founder_grant_denies_access(self):
        device = {
            **self.base,
            "license_kind": "founder_permanent",
            "founder_grant": {
                "authorized": True,
                "founder_id": "founder-account-verified",
                "installation_id": "a" * 32,
                "granted_at": self.now - 100,
                "revoked_at": self.now - 1,
            },
            "id": "a" * 32,
        }
        self.assertFalse(state(device, self.now)["active"])

    def test_blocked_founder_grant_denies_access(self):
        device = {
            **self.base,
            "blocked": True,
            "license_kind": "founder_permanent",
            "founder_grant": {
                "authorized": True,
                "founder_id": "founder-account-verified",
                "installation_id": "a" * 32,
                "granted_at": self.now - 100,
                "revoked_at": None,
            },
            "id": "a" * 32,
        }
        self.assertFalse(state(device, self.now)["active"])


if __name__ == "__main__":
    unittest.main()
