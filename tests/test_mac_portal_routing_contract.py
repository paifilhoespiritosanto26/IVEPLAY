"""Read-only regression checks for PRO device API on the panel-hosted MAC portal."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "admin-platform/panel_hosting_entrypoint.py").read_text(encoding="utf-8")


class MacPortalRoutingContract(unittest.TestCase):
    def test_activation_ticket_is_post_only(self):
        self.assertIn('"/api/device/[0-9a-f]{32}/activation-ticket"', SOURCE)
        self.assertIn('if method == "POST":', SOURCE)

    def test_device_status_route_is_available(self):
        self.assertIn('"/api/device/[0-9a-f]{32}"', SOURCE)

    def test_registration_route_is_available(self):
        self.assertIn('"/api/device/register"', SOURCE)

    def test_portal_config_route_is_available(self):
        self.assertIn('"/api/device/portal-config"', SOURCE)

    def test_portal_is_opt_in(self):
        self.assertIn('IVEPLAY_PANEL_MAC_PORTAL_ENABLED', SOURCE)
        self.assertIn('IVEPLAY_PRIVATE_REGISTRATION_ONLY', SOURCE)


if __name__ == "__main__":
    unittest.main()
