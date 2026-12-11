"""Fail-closed startup tests: no Firebase or network calls."""
import importlib.util
import os
import pathlib
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATH = ROOT / "admin-platform/private_pro_hosting_entrypoint.py"
spec = importlib.util.spec_from_file_location("private_pro_hosting_entrypoint", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class ProHostingStartupTests(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "hosting disabled"):
                module.create_app()

    def test_requires_registration_only(self):
        with patch.dict(os.environ, {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Registration-only"):
                module.create_app()

    def test_rejects_rotation(self):
        env = {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
               "IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED": "yes"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "rotation"):
                module.create_app()

    def test_rejects_emulator(self):
        env = {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
               "FIRESTORE_EMULATOR_HOST": "localhost:8080"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Emulator"):
                module.create_app()

    def test_no_import_side_effects(self):
        self.assertTrue(callable(module.create_app))
        self.assertFalse(hasattr(module, "app"))


if __name__ == "__main__":
    unittest.main()
