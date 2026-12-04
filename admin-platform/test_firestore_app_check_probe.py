import hashlib
import unittest
from unittest.mock import Mock
from flask import Flask
from firestore_app_check import AppCheckDenied
from firestore_app_check_probe import attach_app_check_probe


class AppCheckProbeTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.key = "a" * 64
        self.verify = Mock(return_value=True)
        attach_app_check_probe(self.app, enrollment_hash=hashlib.sha256(self.key.encode()).hexdigest(), verifier=self.verify)
        self.http = self.app.test_client()

    def post(self, key=None, token=None):
        headers = {}
        if key is not None:
            headers["Authorization"] = "Bearer " + key
        if token is not None:
            headers["X-Firebase-AppCheck"] = token
        return self.http.post("/api/device/app-check-probe", headers=headers)

    def test_unknown_device_rejected_before_verification(self):
        self.assertEqual(self.post().status_code, 403)
        self.assertEqual(self.post("b"*64, "token").status_code, 403)
        self.verify.assert_not_called()

    def test_verified_device(self):
        result = self.post(self.key, "token")
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json, {"ok": True, "mode": "app-check-probe"})
        self.verify.assert_called_once_with("token")

    def test_rejected_token(self):
        self.verify.side_effect = AppCheckDenied("invalid")
        self.assertEqual(self.post(self.key, "token").status_code, 403)
        self.verify.side_effect = None
        self.verify.return_value = False
        self.assertEqual(self.post(self.key, "token").status_code, 403)

    def test_local_quota(self):
        from unittest.mock import patch
        from firestore_pilot_budget import PilotBudget
        app = Flask("fixed-clock")
        with patch("firestore_app_check_probe.PilotBudget", return_value=PilotBudget(clock=lambda: 60)):
            attach_app_check_probe(app, enrollment_hash=hashlib.sha256(self.key.encode()).hexdigest(), verifier=self.verify)
        self.http = app.test_client()
        for _ in range(5):
            self.assertEqual(self.post(self.key,"token").status_code, 200)
        self.assertEqual(self.post(self.key,"token").status_code, 429)
        self.assertEqual(self.verify.call_count, 5)
