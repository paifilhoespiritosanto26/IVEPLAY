import os
import unittest
from unittest.mock import MagicMock, patch
from flask import Flask
import firestore_auth as auth
from drive_oauth_routes import register_drive_routes

class DriveRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.testing = True
        self.app.register_error_handler(auth.AuthError, lambda e: ("Forbidden", 403))
        self.db = MagicMock()
        register_drive_routes(self.app, self.db)
        self.http = self.app.test_client()

    def test_disabled(self):
        with patch.dict(os.environ, {"IVEPLAY_DRIVE_OAUTH_ENABLED":"no","IVEPLAY_DRIVE_PROVISIONING":"no"}):
            self.assertEqual(self.http.get("/founder/drive/provision").status_code,404)
            self.assertEqual(self.http.get("/oauth/google/callback").status_code,404)
            for suffix in ("start","complete"):
                self.assertEqual(self.http.post("/api/founder/drive/"+suffix).status_code,404)

    def test_provisioning_flag(self):
        with patch.dict(os.environ, {"IVEPLAY_DRIVE_OAUTH_ENABLED":"yes","IVEPLAY_DRIVE_PROVISIONING":"no"}):
            self.assertEqual(self.http.get("/founder/drive/provision").status_code,404)

            self.assertEqual(self.http.get("/oauth/google/callback").status_code,404)
            for suffix in ("start","complete"):
                self.assertEqual(self.http.post("/api/founder/drive/"+suffix).status_code,404)

    def test_page_and_missing_bearer(self):
        with patch.dict(os.environ, {"IVEPLAY_DRIVE_OAUTH_ENABLED":"yes","IVEPLAY_DRIVE_PROVISIONING":"yes"}):
            page=self.http.get("/founder/drive/provision")
            self.assertEqual(page.status_code,200)
            self.assertEqual(page.headers["Cache-Control"],"no-store")
            self.assertIn("form-action 'none'",page.headers["Content-Security-Policy"])
            for suffix in ("start","complete"):
                self.assertEqual(self.http.post("/api/founder/drive/"+suffix).status_code,403)

    def test_reseller_denied_before_exchange(self):
        with patch.dict(os.environ, {"IVEPLAY_DRIVE_OAUTH_ENABLED":"yes","IVEPLAY_DRIVE_PROVISIONING":"yes"}), patch("drive_oauth_routes.authorize_drive_session",side_effect=auth.AuthError("Forbidden")), patch("drive_oauth_routes.exchange_authorization_code") as exchange, patch("drive_oauth_routes.begin_attempt") as begin:
            for suffix in ("start","complete"):
                self.assertEqual(self.http.post("/api/founder/drive/"+suffix,headers={"Authorization":"Bearer fake"}).status_code,403)
            exchange.assert_not_called()
            begin.assert_not_called()


    def test_mobile_callback_rejects_missing_session(self):
        with patch.dict(os.environ, {"IVEPLAY_DRIVE_OAUTH_ENABLED":"yes","IVEPLAY_DRIVE_PROVISIONING":"yes"}), patch("drive_oauth_routes.authorize_drive_session",side_effect=auth.AuthError("Invalid session")), patch("drive_oauth_routes.exchange_authorization_code") as exchange:
            result=self.http.get("/oauth/google/callback?code=fake&state=fake")
            self.assertEqual(result.status_code,303)
            self.assertTrue(result.location.endswith("?result=failed&stage=session"))
            exchange.assert_not_called()

    def test_mobile_callback_success(self):
        with patch.dict(os.environ, {"IVEPLAY_DRIVE_OAUTH_ENABLED":"yes","IVEPLAY_DRIVE_PROVISIONING":"yes","GOOGLE_DRIVE_CLIENT_ID":"test.apps.googleusercontent.com","GOOGLE_DRIVE_CLIENT_SECRET":"fake"}), patch("drive_oauth_routes.authorize_drive_session"), patch("drive_oauth_routes.consume_attempt",return_value="verifier") as consume, patch("drive_oauth_routes.exchange_authorization_code",return_value={"refresh_token":"fake-refresh"}), patch("drive_oauth_routes.DriveTokenVault") as vault:
            self.http.set_cookie("drive_provision_session","fake-session",path="/oauth/google/callback")
            result=self.http.get("/oauth/google/callback?code=fake&state=fake",base_url="https://localhost")
            self.assertEqual(result.status_code,303)
            self.assertTrue(result.location.endswith("?result=success"))
            consume.assert_called_once_with(self.db,"fake-session","fake")
            vault.return_value.save_refresh_token.assert_called_once_with("fake-refresh")
            self.assertIn("Max-Age=0",result.headers["Set-Cookie"])
