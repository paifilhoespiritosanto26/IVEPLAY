import unittest
from firestore_streaming_trial_state import trial_projection

class TrialStateTests(unittest.TestCase):
    def test_supplier_durations(self):
        device={"owner_id":"seller","app":"original"}
        for seconds in (1800,7200,14400,86400):
            row={**device,"status":"issued","expires_at":1000+seconds}
            self.assertEqual(trial_projection(row,device,1000)["state"],"active")
            self.assertEqual(trial_projection(row,device,1000+seconds)["state"],"expired")
            self.assertEqual(trial_projection(row,device,1000)["expires_at"],1000+seconds)
    def test_missing_and_mismatched(self):
        device={"owner_id":"seller","app":"original"}
        self.assertEqual(trial_projection(None,device,1000)["state"],"not_started")
        for row in ({**device,"owner_id":"other","status":"issued","expires_at":2000},
                    {**device,"app":"pro","status":"issued","expires_at":2000},
                    {**device,"status":"pending","expires_at":2000},
                    {**device,"status":"issued","expires_at":True}):
            self.assertEqual(trial_projection(row,device,1000)["state"],"unavailable")
