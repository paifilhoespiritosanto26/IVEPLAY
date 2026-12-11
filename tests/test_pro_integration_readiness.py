"""Static integration gate: PRO branch must contain its required backend."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
REQUIRED = (
    "admin-platform/private_pro_hosting_entrypoint.py",
    "admin-platform/firestore_device_surface.py",
    "admin-platform/firestore_private_preflight.py",
    "admin-platform/firestore_devices.py",
    "admin-platform/panel_hosting_entrypoint.py",
    "admin-platform/android-integration/IveLicenseClient.kt",
)

class IntegrationReadiness(unittest.TestCase):
    def test_required_source_files_present(self):
        missing = [name for name in REQUIRED if not (ROOT / name).is_file()]
        self.assertEqual([], missing, "Missing backend source dependencies: " + ", ".join(missing))

    def test_device_host_exports_factory(self):
        source = (ROOT / REQUIRED[0]).read_text()
        self.assertIn("def create_app():", source)
        self.assertIn("create_private_device_app(client)", source)

if __name__ == "__main__":
    unittest.main()
