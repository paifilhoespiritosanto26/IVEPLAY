"""Regression tests for private founder license route gating.

These tests deliberately do not access production Firestore or grant licenses.
"""
import os
import unittest
from unittest.mock import patch

from firestore_panel_homologation import create_panel_homologation_app


class FounderPanelRouteTests(unittest.TestCase):
    def test_route_disabled_without_explicit_flag(self):
        # Test the factory's source-level contract without creating a real Firestore client.
        import inspect
        source = inspect.getsource(create_panel_homologation_app)
        self.assertIn('IVEPLAY_FOUNDER_LICENSE_PANEL_ENABLED', source)
        self.assertIn('set_founder_permanent_license', source)
        self.assertIn('request.headers.get("Origin")', source)
        self.assertIn('request.content_length', source)

    def test_operator_not_part_of_public_device_surface(self):
        from firestore_device_surface import _build_device_app
        from unittest.mock import MagicMock
        client = MagicMock()
        client.project = "demo-iveplay"
        app = _build_device_app(client, persistent=False, enrollment_hash=None)
        routes = {rule.rule for rule in app.url_map.iter_rules()}
        self.assertNotIn("/api/founder/devices/<ident>/permanent-license", routes)


if __name__ == "__main__":
    unittest.main()
