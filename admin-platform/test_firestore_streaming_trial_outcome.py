import unittest
from firestore_streaming_trial_outcome import outcome_patch

class TrialOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.row = {"request_id": "r1", "status": "pending", "expires_at": None}

    def test_issued(self):
        self.assertEqual(outcome_patch(self.row, "r1", "issued", 100, 1800),
                         {"status": "issued", "expires_at": 1800, "updated_at": 100})

    def test_failure_and_uncertainty(self):
        for state in ("failed", "uncertain"):
            self.assertEqual(outcome_patch(self.row, "r1", state, 100)["status"], state)

    def test_duplicate(self):
        row = dict(self.row, status="issued", expires_at=1800)
        self.assertEqual(outcome_patch(row, "r1", "issued", 100, 1800), {})
        with self.assertRaises(ValueError):
            outcome_patch(row, "r1", "issued", 100, 1900)

    def test_wrong_request(self):
        with self.assertRaises(PermissionError):
            outcome_patch(self.row, "other", "failed", 100)

    def test_expiry(self):
        for expiry in (None, True, 100, 99):
            with self.assertRaises(ValueError):
                outcome_patch(self.row, "r1", "issued", 100, expiry)

    def test_no_replay_after_uncertain(self):
        with self.assertRaises(ValueError):
            outcome_patch(dict(self.row, status="uncertain"), "r1", "issued", 100, 1800)
