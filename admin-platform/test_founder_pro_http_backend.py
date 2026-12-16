"""Ten live-Flask contract checks using the backend's real import boundary.

No Firebase access, writes, or external payments are performed.
"""
import os
import unittest
from unittest.mock import patch
from flask import Flask
import founder_pro_grant_route as route


class FounderProHTTPBackendTests(unittest.TestCase):
    def setUp(self):
        self.flag = patch.dict(os.environ, {"IVEPLAY_PRIVATE_FOUNDER_PRO_GRANT_ENABLED": "yes"})
        self.flag.start()
        self.addCleanup(self.flag.stop)
        app = Flask(__name__)
        self.assertTrue(route.register_founder_pro_grant_route(app, object()))
        self.client = app.test_client()
        self.url = "/api/founder/pro/permanent-license"
        self.headers = {"Authorization": "Bearer " + "t" * 43}
        self.payload = {"installation_id": "a" * 32, "expected_mac": "02:CC:13:F9:99:BE"}

    def test_01_missing_bearer(self):
        self.assertEqual(self.client.post(self.url, json=self.payload).status_code, 401)

    def test_02_bad_authorization_scheme(self):
        self.assertEqual(self.client.post(self.url, headers={"Authorization": "Basic foo"}, json=self.payload).status_code, 401)

    def test_03_oversized_bearer(self):
        self.assertEqual(self.client.post(self.url, headers={"Authorization": "Bearer " + "x" * 400}, json=self.payload).status_code, 401)

    def test_04_missing_json(self):
        self.assertEqual(self.client.post(self.url, headers=self.headers, data="not-json").status_code, 400)

    def test_05_extra_field(self):
        self.assertEqual(self.client.post(self.url, headers=self.headers, json={**self.payload, "founder": True}).status_code, 400)

    def test_05b_oversized_body_rejected(self):
        response = self.client.post(self.url, headers=self.headers,
                                    data="x" * 2048, content_type="application/json")
        self.assertEqual(response.status_code, 400)

    def test_06_invalid_id(self):
        self.assertEqual(self.client.post(self.url, headers=self.headers, json={**self.payload, "installation_id": "invalid"}).status_code, 400)

    def test_07_invalid_mac(self):
        self.assertEqual(self.client.post(self.url, headers=self.headers, json={**self.payload, "expected_mac": "00:11:22:33:44:55"}).status_code, 400)

    def test_08_reseller_session(self):
        with patch.object(route, "grant_founder_pro_license", side_effect=route.AuthError("denied")):
            self.assertEqual(self.client.post(self.url, headers=self.headers, json=self.payload).status_code, 403)

    def test_09_conflicting_license(self):
        with patch.object(route, "grant_founder_pro_license", side_effect=route.FounderGrantError("conflict")):
            self.assertEqual(self.client.post(self.url, headers=self.headers, json=self.payload).status_code, 409)

    def test_10_valid_founder_request(self):
        with patch.object(route, "grant_founder_pro_license", return_value={"status": "authorized"}) as grant:
            response = self.client.post(self.url, headers=self.headers, json=self.payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "authorized")
        grant.assert_called_once()


if __name__ == "__main__":
    unittest.main()
