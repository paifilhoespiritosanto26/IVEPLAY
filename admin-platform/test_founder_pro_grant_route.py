"""HTTP contract tests for staged private founder PRO route."""
import os
import sys
import types
import unittest
from unittest.mock import patch
from flask import Flask

auth = types.ModuleType("firestore_auth")
auth.AuthError = type("AuthError", (Exception,), {})
auth.ref = lambda *a: None
auth.session_actor = lambda *a: None
sys.modules.setdefault("firestore_auth", auth)

import founder_pro_grant_route as route


class FounderProRouteTests(unittest.TestCase):
    def setUp(self):
        self.flag = patch.dict(os.environ, {"IVEPLAY_PRIVATE_FOUNDER_PRO_GRANT_ENABLED": "yes"})
        self.flag.start()
        self.addCleanup(self.flag.stop)
        self.app = Flask(__name__)
        self.assertTrue(route.register_founder_pro_grant_route(self.app, object()))
        self.client = self.app.test_client()
        self.path = "/api/founder/pro/permanent-license"
        self.payload = {"installation_id": "a" * 32, "expected_mac": "02:CC:13:F9:99:BE"}
        self.headers = {"Authorization": "Bearer " + "x" * 43}

    def test_missing_session_denied(self):
        response = self.client.post(self.path, json=self.payload)
        self.assertEqual(response.status_code, 401)

    def test_malformed_payload_denied(self):
        response = self.client.post(self.path, headers=self.headers, json={"installation_id": "bad"})
        self.assertEqual(response.status_code, 400)

    def test_non_founder_denied(self):
        with patch.object(route, "grant_founder_pro_license", side_effect=route.AuthError("Forbidden")):
            response = self.client.post(self.path, headers=self.headers, json=self.payload)
        self.assertEqual(response.status_code, 403)

    def test_ineligible_installation_denied(self):
        with patch.object(route, "grant_founder_pro_license", side_effect=route.FounderGrantError("Invalid")):
            response = self.client.post(self.path, headers=self.headers, json=self.payload)
        self.assertEqual(response.status_code, 409)

    def test_success(self):
        with patch.object(route, "grant_founder_pro_license", return_value={"status": "authorized"}) as grant:
            response = self.client.post(self.path, headers=self.headers, json=self.payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "authorized")
        self.assertEqual(grant.call_args.args[1:], ("x" * 43, "a" * 32, "02:CC:13:F9:99:BE"))

    def test_flag_off(self):
        with patch.dict(os.environ, {"IVEPLAY_PRIVATE_FOUNDER_PRO_GRANT_ENABLED": "no"}):
            app = Flask("disabled")
            self.assertFalse(route.register_founder_pro_grant_route(app, object()))
            self.assertNotIn(self.path, [rule.rule for rule in app.url_map.iter_rules()])


if __name__ == "__main__":
    unittest.main()
