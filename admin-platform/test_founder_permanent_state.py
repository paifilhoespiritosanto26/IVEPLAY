"""Contract tests for server-side permanent PRO founder authorization."""
import unittest
from firestore_devices import state

MAC = "02:12:34:56:AB:CD"

def record(**changes):
    row = dict(app="pro", mac=MAC, blocked=False, recovery_pending=False,
               trial_started_at=None, trial_restricted=False, expires_at=None,
               license_kind="founder_permanent", founder_permanent_authorized=True)
    row.update(changes)
    return row

class FounderPermanentStateTests(unittest.TestCase):
    def test_explicit_authorization_is_permanent_but_still_server_confirmed(self):
        result = state(record(), 1000)
        self.assertTrue(result["active"])
        self.assertEqual(result["license_kind"], "founder_permanent")
        self.assertIsNone(result["expires_at"])
        self.assertFalse(result["trial_available"])
        self.assertEqual(result["server_time"], 1000)

    def test_missing_authorization_does_not_grant_permanent_access(self):
        for value in (None, False, "true", 1):
            with self.subTest(value=value):
                result = state(record(founder_permanent_authorized=value), 1000)
                self.assertFalse(result["active"])
                self.assertEqual(result["license_kind"], "unknown")

    def test_blocked_recovery_and_expiry_mismatch_fail_closed(self):
        for changes in (dict(blocked=True), dict(recovery_pending=True),
                        dict(expires_at=5000), dict(app="original")):
            with self.subTest(changes=changes):
                self.assertFalse(state(record(**changes), 1000)["active"])

    def test_paid_and_trial_licenses_remain_unchanged(self):
        self.assertTrue(state(record(license_kind="paid", expires_at=2000), 1000)["active"])
        self.assertFalse(state(record(license_kind="paid", expires_at=999), 1000)["active"])
        self.assertEqual(state(record(license_kind="trial", expires_at=2000), 1000)["license_kind"], "trial")

if __name__ == "__main__":
    unittest.main()
