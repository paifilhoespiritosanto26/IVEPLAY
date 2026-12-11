"""Read-only regression checks for PRO device API on the panel-hosted MAC portal."""
import ast
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "admin-platform/panel_hosting_entrypoint.py").read_text(encoding="utf-8")

# Execute only the pure allowlist function, without importing Firestore or Flask.
node = next(n for n in ast.parse(SOURCE).body if isinstance(n, ast.FunctionDef) and n.name == "_mac_portal_route")
namespace = {}
exec(compile(ast.Module(body=[node], type_ignores=[]), "routing-contract", "exec"), namespace)
route = namespace["_mac_portal_route"]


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

    def test_live_routing_allowlist(self):
        ident = "a" * 32
        self.assertTrue(route("POST", "/api/device/register"))
        self.assertTrue(route("GET", "/api/device/portal-config"))
        self.assertTrue(route("GET", f"/api/device/{ident}"))
        self.assertTrue(route("POST", f"/api/device/{ident}/activation-ticket"))
        self.assertTrue(route("GET", "/activation-checkout"))
        self.assertFalse(route("GET", "/api/device/register"))
        self.assertFalse(route("GET", f"/api/device/{ident}/activation-ticket"))
        self.assertFalse(route("POST", f"/api/device/{ident}"))
        self.assertFalse(route("GET", "/api/admin/apps"))
        self.assertFalse(route("POST", "/api/login"))
        self.assertFalse(route("GET", "/api/wallet"))
        self.assertFalse(route("GET", "/api/device/../../admin"))
        self.assertFalse(route("GET", "/api/device/" + "A" * 32))

    def test_portal_is_opt_in(self):
        self.assertIn('IVEPLAY_PANEL_MAC_PORTAL_ENABLED', SOURCE)
        self.assertIn('IVEPLAY_PRIVATE_REGISTRATION_ONLY', SOURCE)


if __name__ == "__main__":
    unittest.main()
