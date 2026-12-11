#!/usr/bin/env python3
"""Read-only source contract checks to prevent known PRO activation regressions.

These checks are guards, not substitutes for Android instrumentation or server tests.
"""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
PANEL = ROOT / "admin-platform/android-integration/IveActivationPanel.kt"
CLIENT = ROOT / "admin-platform/android-integration/IveLicenseClient.kt"
BUILD = ROOT / "app/build.gradle.kts"


class ProActivationRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = PANEL.read_text(encoding="utf-8")
        cls.client = CLIENT.read_text(encoding="utf-8")
        cls.build = BUILD.read_text(encoding="utf-8")

    def test_qr_requires_authenticated_checkout_path(self):
        self.assertTrue('uri.path == "/activation-checkout"' in self.panel or 'uri.rawPath == "/activation-checkout"' in self.panel)
        self.assertRegex(self.panel, r"uri\.rawFragment\?\.matches\(Regex\(")
        self.assertNotIn("uri.fragment == null", self.panel)

    def test_qr_uses_validated_portal_url(self):
        self.assertIn("updateQr(portalUrl)", self.panel)
        self.assertIn("portalUrl = address?.takeIf", self.panel)

    def test_checkout_ticket_is_obtained_from_server(self):
        self.assertIn("/activation-ticket", self.client)
        self.assertIn("activationCheckoutUrl", self.client)\n        self.assertIn("client.activationCheckoutUrl()", (ROOT / "admin-platform/android-integration/IveActivationController.kt").read_text(encoding="utf-8"))

    def test_pro_package_is_not_original(self):
        self.assertIn('applicationId = "com.ive.play.pro"', self.build)

    def test_pro_build_endpoint_is_explicit(self):
        self.assertIn('iveLicensePilotUrl', self.build)
        self.assertIn('LICENSE_PILOT_URL', self.build)


if __name__ == "__main__":
    unittest.main()
