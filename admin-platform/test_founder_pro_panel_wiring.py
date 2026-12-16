"""Static integration checks for the private founder route wiring.

These checks intentionally do not connect to Firebase or mutate production data.
"""
import os
import unittest
from unittest.mock import patch
from flask import Flask
import firestore_panel_homologation as panel
import founder_pro_grant_route as route


class FounderProPanelWiringTests(unittest.TestCase):
    def test_route_not_in_default_panel_allowlist(self):
        self.assertNotIn("/api/founder/pro/permanent-license", panel.PANEL_RULES)

    def test_disabled_flag_registers_nothing(self):
        app = Flask("founder-disabled")
        with patch.dict(os.environ, {"IVEPLAY_PRIVATE_FOUNDER_PRO_GRANT_ENABLED": "no"}):
            self.assertFalse(route.register_founder_pro_grant_route(app, object()))
        self.assertNotIn("/api/founder/pro/permanent-license",
                         [rule.rule for rule in app.url_map.iter_rules()])

    def test_enabled_flag_registers_post_only(self):
        app = Flask("founder-enabled")
        with patch.dict(os.environ, {"IVEPLAY_PRIVATE_FOUNDER_PRO_GRANT_ENABLED": "yes"}):
            self.assertTrue(route.register_founder_pro_grant_route(app, object()))
        rules = [r for r in app.url_map.iter_rules()
                 if r.rule == "/api/founder/pro/permanent-license"]
        self.assertEqual(len(rules), 1)
        self.assertIn("POST", rules[0].methods)
        self.assertNotIn("GET", rules[0].methods)

    def test_private_device_router_never_accepts_founder_grant(self):
        from panel_hosting_entrypoint import _private_device_route, _mac_portal_route
        path = "/api/founder/pro/permanent-license"
        self.assertFalse(_private_device_route("POST", path))
        self.assertFalse(_mac_portal_route("POST", path))


if __name__ == "__main__":
    unittest.main()
