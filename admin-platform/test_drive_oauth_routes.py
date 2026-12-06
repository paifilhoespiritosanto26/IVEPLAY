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
