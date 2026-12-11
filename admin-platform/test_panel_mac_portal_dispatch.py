"""Regression tests for the same-host MAC portal dispatch."""
import os
import unittest
from unittest.mock import patch

from flask import Flask
from panel_hosting_entrypoint import _attach_mac_portal, _mac_portal_route, _attach_mac_visual


class SameHostMacPortalTests(unittest.TestCase):
    def test_exact_route_allowlist(self):
        ident = "a" * 32
        for method, path in (
            ("GET", "/activation-preview"),
            ("HEAD", "/activation-preview/assets/logo.png"),
            ("GET", "/activation-checkout"),
            ("GET", "/activation-checkout.js"),
            ("GET", f"/api/device/{ident}/activation-quote"),
            ("POST", f"/api/device/{ident}/activation-ticket"),
            ("POST", "/api/activation-checkout/quote"),
            ("POST", "/api/activation-checkout/sandbox-charge"),
            ("POST", "/api/activation-checkout/sandbox-qr"),
            ("POST", "/api/activation-checkout/sandbox-status"),
            ("POST", "/api/activation-checkout/sandbox-complete"),
        ):
            with self.subTest(method=method, path=path):
                self.assertTrue(_mac_portal_route(method, path))

    def test_never_forward_admin_enrollment_recovery_or_wrong_methods(self):
        ident = "a" * 32
        for method, path in (
            ("GET", "/admin"), ("GET", "/health"),
            ("POST", "/api/login"), ("POST", "/api/device/register"),
            ("POST", f"/api/device/{ident}/trial"),
            ("POST", f"/api/device/{ident}/claim-code"),
            ("POST", "/api/device/recover"),
            ("POST", "/api/asaas/sandbox/webhook"),
            ("GET", "/activation-preview/assets/other.png"),
            ("GET", "/activation-checkout/"),
            ("GET", "/api/activation-checkout/quote"),
            ("DELETE", "/activation-checkout"),
            ("POST", "/api/device/not-an-id/activation-ticket"),
        ):
            with self.subTest(method=method, path=path):
                self.assertFalse(_mac_portal_route(method, path))

    def test_disabled_flag_does_not_change_panel(self):
        panel = Flask("panel")
        original = panel.wsgi_app
        with patch.dict(os.environ, {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "no"}):
            _attach_mac_portal(panel, object())
        self.assertEqual(panel.wsgi_app, original)
        self.assertNotIn("wsgi_app", panel.__dict__)

    def test_dispatch_preserves_separate_flask_guards(self):
        panel = Flask("panel")
        device = Flask("device")

        @panel.get("/admin")
        def admin():
            return "panel"

        @device.get("/activation-preview")
        @device.get("/activation-checkout")
        @device.post("/api/activation-checkout/quote")
        def checkout():
            return "device"

        @device.before_request
        def guarded():
            from flask import request
            if request.path.startswith("/api/"):
                return "device guard", 403

        @device.post("/api/device/register")
        def register():
            return "must not be exposed"

        flags = {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
                 "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED": "no"}
        with patch.dict(os.environ, flags), patch(
            "firestore_device_surface.create_private_device_app", return_value=device
        ):
            _attach_mac_portal(panel, object())
        with panel.test_client() as http:
            self.assertEqual(http.get("/admin").data, b"panel")
            self.assertEqual(http.get("/activation-checkout").data, b"device")
            self.assertEqual(http.post("/api/activation-checkout/quote").status_code, 403)
            self.assertEqual(http.post("/api/device/register").status_code, 404)

    def test_checkout_disabled_when_pilot_flags_missing_or_rotation_enabled(self):
        valid = {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
                 "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED": "no"}
        for changed, value in (
            ("IVEPLAY_PANEL_MAC_PORTAL_ENABLED", "no"),
            ("IVEPLAY_PRIVATE_REGISTRATION_ONLY", "no"),
            ("IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED", "no"),
            ("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "yes"),
        ):
            with self.subTest(flag=changed):
                panel = Flask("panel")
                original = panel.wsgi_app
                flags = dict(valid)
                flags[changed] = value
                with patch.dict(os.environ, flags):
                    _attach_mac_portal(panel, object())
                self.assertNotIn("wsgi_app", panel.__dict__)
                self.assertEqual(panel.test_client().get("/activation-checkout").status_code, 404)
                self.assertEqual(panel.test_client().post("/api/activation-checkout/quote").status_code, 404)

    def test_failed_device_factory_keeps_panel(self):
        panel = Flask("panel")
        original = panel.wsgi_app
        flags = {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
                 "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED": "no"}
        with patch.dict(os.environ, flags), patch(
            "firestore_device_surface.create_private_device_app", side_effect=RuntimeError()
        ):
            _attach_mac_portal(panel, object())
        self.assertEqual(panel.wsgi_app, original)
        self.assertNotIn("wsgi_app", panel.__dict__)



    def test_visual_preview_has_plans_and_preserves_panel(self):
        panel = Flask("panel")

        @panel.get("/admin")
        def admin():
            return "panel"

        with patch.dict(os.environ, {"IVEPLAY_PANEL_MAC_VISUAL_ENABLED": "yes"}):
            _attach_mac_visual(panel)
        with panel.test_client() as http:
            response = http.get("/activation-visual")
            self.assertEqual(response.status_code, 200)
            for label in ("R$ 5,00", "R$ 10,00", "R$ 20,00", "Teste visual"):
                self.assertIn(label, response.get_data(as_text=True))
            self.assertIn("form-action 'none'", response.headers["Content-Security-Policy"])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(http.get("/admin").data, b"panel")
            self.assertEqual(http.post("/activation-visual").status_code, 404)
            self.assertEqual(http.get("/activation-visual/assets/private.png").status_code, 404)
            self.assertEqual(http.post("/api/activation-checkout/quote").status_code, 404)

    def test_visual_preview_off_by_default(self):
        panel = Flask("panel")
        with patch.dict(os.environ, {"IVEPLAY_PANEL_MAC_VISUAL_ENABLED": "no"}):
            _attach_mac_visual(panel)
        self.assertNotIn("wsgi_app", panel.__dict__)
        self.assertEqual(panel.test_client().get("/activation-visual").status_code, 404)


if __name__ == "__main__":
    unittest.main()
