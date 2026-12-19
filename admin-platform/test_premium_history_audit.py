import os
import unittest
from unittest.mock import Mock, patch
from datetime import datetime, timezone
import premium_history_audit as h


class History(unittest.TestCase):
    def setUp(self):
        self.ident, self.mac = "a"*32, "02:01:02:03:04:05"
        self.env = {"IVEPLAY_PREMIUM_HISTORY_CHECK_ENABLED": "yes",
                    "IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID": self.ident,
                    "IVEPLAY_PREMIUM_RECOVERY_MAC": self.mac}
        self.db = Mock()
        self.tx = self.db.transaction.return_value
        self.index = h.p._digest("premium:" + self.mac)
        self.docs = {}
        for col, key in (("device_macs", self.index), ("device_keys", "b"*64)):
            doc = Mock(id=key)
            doc.create_time = doc.update_time = datetime.now(timezone.utc).replace(microsecond=0)
            doc.to_dict.return_value = {"id": self.ident}
            self.docs[col] = [doc]
        self.docs["device_keys"][0].create_time = self.docs["device_keys"][0].update_time = self.docs["device_macs"][0].create_time

    def read(self, trial_field=None):
        cloud = Mock()
        cloud.firestore.transactional = lambda f: f
        with patch.dict(os.environ, self.env, clear=True), patch.dict(
                "sys.modules", {"google.cloud": cloud}), patch.object(
                h.p, "_boundary"), patch.object(h.p, "_row", side_effect=lambda c,t,k,v:
                    getattr(self, "pilot", None) if k == "system" else {"id":self.ident}), patch.object(
                h.p, "_references", side_effect=lambda c,t,k,f,v: [Mock()] if (k == "persistent_trial_index" and f == trial_field and v == self.ident) else self.docs.get(k, [])):
            self.db.collection.return_value.document.return_value.get.return_value.exists = False
            return h.inspect_history(self.db)

    def test_read_only_redacted(self):
        result = self.read()
        self.db.transaction.assert_called_once_with(read_only=True)
        self.assertFalse(self.tx.mock_calls)
        self.assertTrue(result["same_creation_time"] and result["unchanged"])
        self.assertFalse(result["recovery_authorized"] or result["license_granted"])
        for secret in (self.mac, self.ident, self.index, "b"*64):
            self.assertNotIn(secret, str(result))

    def test_audit_is_only_a_lead(self):
        self.docs["audit_events"] = [Mock()]
        result = self.read()
        self.assertTrue(result["audit_events"])
        self.assertFalse(result["recovery_authorized"])

    def test_changed_key(self):
        self.docs["device_keys"][0].update_time = None
        self.assertFalse(self.read()["unchanged"])

    def test_duplicate(self):
        self.docs["device_keys"] *= 2
        self.assertRaises(h.p.RecoveryError, self.read)

    def test_existing_mac(self):
        self.docs["installations"] = [Mock()]
        self.assertRaises(h.p.RecoveryError, self.read)

    def test_disabled(self):
        self.env.clear()
        self.assertRaises(h.p.RecoveryError, self.read)
        self.db.transaction.assert_not_called()

    def test_apply_refused(self):
        self.env["IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED"] = "yes"
        self.assertRaises(h.p.RecoveryError, self.read)
        self.db.transaction.assert_not_called()

    def test_trial_index_both_schemas(self):
        for field in ("id", "installation_id"):
            with self.subTest(field=field):
                self.assertTrue(self.read(trial_field=field)["persistent_trial_index"])

    def test_matching_pilot_no_repeat_trial_or_grant(self):
        start = int(self.docs["device_macs"][0].create_time.timestamp()) - 1
        self.pilot = dict(installation_id=self.ident, started_at=start,
                          expires_at=start + 259200)
        result = self.read()
        self.assertEqual(result["pilot_trial"], "prior_three_day_trial")
        for field in ("trial_granted", "license_granted", "recovery_authorized"):
            self.assertIs(result[field], False)
        self.assertFalse(self.tx.mock_calls)

    def test_unrelated_pilot(self):
        self.pilot = dict(installation_id="c"*32)
        self.assertEqual(self.read()["pilot_trial"], "no_match")

    def test_invalid_pilot_dates(self):
        self.pilot = dict(installation_id=self.ident, started_at=True, expires_at=259201)
        self.assertEqual(self.read()["pilot_trial"], "review_required")
