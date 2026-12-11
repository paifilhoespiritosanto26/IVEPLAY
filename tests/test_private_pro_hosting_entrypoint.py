"""Fail-closed startup tests: no Firebase or network calls."""
import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest.mock import Mock, patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATH = ROOT / "admin-platform/private_pro_hosting_entrypoint.py"
spec = importlib.util.spec_from_file_location("private_pro_hosting_entrypoint", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


VALID_HOMOLOGATION = {
    "IVEPLAY_PRIVATE_PILOT_ENABLED": "yes",
    "IVEPLAY_HOMOLOGATION_PROJECT": "iveplay",
    "IVEPLAY_HOMOLOGATION_DATABASE": "(default)",
    "IVEPLAY_HOMOLOGATION_CONFIRMED": "yes",
    "IVEPLAY_HOMOLOGATION_WRITE_TEST": "no",
}


class ProHostingStartupTests(unittest.TestCase):
    def test_disabled_by_default(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "hosting disabled"):
                module.create_app()

    def test_requires_registration_only(self):
        with patch.dict(os.environ, {**VALID_HOMOLOGATION, "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Registration-only"):
                module.create_app()

    def test_rejects_rotation(self):
        env = {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
               "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
               "IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED": "yes"}
        with patch.dict(os.environ, {**VALID_HOMOLOGATION, **env}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "rotation"):
                module.create_app()

    def test_rejects_emulator(self):
        env = {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
               "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
               "FIRESTORE_EMULATOR_HOST": "localhost:8080"}
        with patch.dict(os.environ, {**VALID_HOMOLOGATION, **env}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Emulator"):
                module.create_app()

    def test_valid_mocked_startup_has_required_routes(self):
        env = {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
               "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes"}
        credential = types.ModuleType("google.oauth2.service_account")
        identity = Mock(project_id="iveplay",
                        service_account_email="iveplay-render@iveplay.iam.gserviceaccount.com")
        credential.Credentials = Mock()
        credential.Credentials.from_service_account_file.return_value = identity
        cloud = types.ModuleType("google.cloud.firestore")
        client = Mock()
        cloud.Client = Mock(return_value=client)
        surface = types.ModuleType("firestore_device_surface")
        app = Mock()
        app.url_map.iter_rules.return_value = [
            Mock(rule=p) for p in (
                "/api/device/register", "/api/device/portal-config",
                "/api/device/<ident>", "/api/device/<ident>/activation-ticket",
                "/activation-checkout")]
        surface.create_private_device_app = Mock(return_value=app)
        with patch.dict(os.environ, {**VALID_HOMOLOGATION, **env}, clear=True), patch.dict(
            sys.modules, {"google": types.ModuleType("google"),
                          "google.cloud": types.ModuleType("google.cloud"),
                          "google.oauth2": types.ModuleType("google.oauth2"),
                          "google.cloud.firestore": cloud,
                          "google.oauth2.service_account": credential,
                          "firestore_device_surface": surface}):
            self.assertIs(module.create_app(), app)
        client.close.assert_not_called()

    def test_missing_route_closes_client(self):
        env = {"IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
               "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes"}
        credential = types.ModuleType("google.oauth2.service_account")
        credential.Credentials = Mock()
        credential.Credentials.from_service_account_file.return_value = Mock(
            project_id="iveplay",
            service_account_email="iveplay-render@iveplay.iam.gserviceaccount.com")
        cloud = types.ModuleType("google.cloud.firestore")
        client = Mock()
        cloud.Client = Mock(return_value=client)
        surface = types.ModuleType("firestore_device_surface")
        app = Mock()
        app.url_map.iter_rules.return_value = [Mock(rule="/health")]
        surface.create_private_device_app = Mock(return_value=app)
        with patch.dict(os.environ, {**VALID_HOMOLOGATION, **env}, clear=True), patch.dict(
            sys.modules, {"google": types.ModuleType("google"),
                          "google.cloud": types.ModuleType("google.cloud"),
                          "google.oauth2": types.ModuleType("google.oauth2"),
                          "google.cloud.firestore": cloud,
                          "google.oauth2.service_account": credential,
                          "firestore_device_surface": surface}):
            with self.assertRaisesRegex(RuntimeError, "routes unavailable"):
                module.create_app()
        client.close.assert_called_once()

    def test_checkout_requires_opt_in(self):
        with patch.dict(os.environ, {**VALID_HOMOLOGATION,
            "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
            "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "checkout"):
                module.create_app()

    def test_recovery_identity_is_forbidden(self):
        with patch.dict(os.environ, {**VALID_HOMOLOGATION,
            "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
            "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
            "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
            "IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID": "abc"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "recovery identity"):
                module.create_app()

    def test_recovery_mode_is_forbidden(self):
        with patch.dict(os.environ, {**VALID_HOMOLOGATION,
            "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
            "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
            "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
            "IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED": "yes"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "recovery"):
                module.create_app()

    def test_multi_app_registration_is_forbidden(self):
        with patch.dict(os.environ, {**VALID_HOMOLOGATION,
            "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
            "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
            "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
            "IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION": "yes"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "multi-app"):
                module.create_app()

    def test_scoped_trial_mac_is_forbidden(self):
        with patch.dict(os.environ, {**VALID_HOMOLOGATION,
            "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
            "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
            "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes",
            "IVEPLAY_PRIVATE_SCOPED_TRIAL_MAC": "02:00:00:00:00:01"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "trial MAC"):
                module.create_app()

    def test_rejects_unconfirmed_homologation(self):
        env = {**VALID_HOMOLOGATION, "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_HOMOLOGATION_CONFIRMED": "no"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "Homologation"):
                module.create_app()

    def test_rejects_wrong_firestore_project(self):
        env = {**VALID_HOMOLOGATION, "IVEPLAY_PRO_DEVICE_HOST_ENABLED": "yes",
               "IVEPLAY_HOMOLOGATION_PROJECT": "other"}
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaisesRegex(RuntimeError, "project"):
                module.create_app()

    def test_no_import_side_effects(self):
        self.assertTrue(callable(module.create_app))
        self.assertFalse(hasattr(module, "app"))


if __name__ == "__main__":
    unittest.main()
