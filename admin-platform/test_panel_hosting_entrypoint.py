import unittest
from unittest.mock import Mock, patch
import panel_hosting_entrypoint as entry

class PanelHostingEntrypointTests(unittest.TestCase):
    def test_device_api_route_allowlist(self):
        route = entry._private_device_route
        device = "a" * 32
        self.assertTrue(route("POST", "/api/device/register"))
        self.assertTrue(route("GET", "/api/device/" + device))
        self.assertTrue(route("GET", "/api/device/" + device + "/streaming-offer"))
        self.assertFalse(route("POST", "/api/device/" + device + "/trial"))
        self.assertFalse(route("POST", "/api/device/" + device + "/claim-code"))
        self.assertFalse(route("GET", "/api/device/register"))
        self.assertFalse(route("POST", "/api/device/" + device))
        self.assertFalse(route("POST", "/api/device/" + device + "/transfer"))
        self.assertFalse(route("DELETE", "/api/device/" + device))
        self.assertFalse(route("PATCH", "/api/device/" + device))
        self.assertFalse(route("POST", "/api/device/" + device + "/recovery-code"))
        self.assertFalse(route("POST", "/api/device/recover"))
        self.assertFalse(route("GET", "/api/device/" + device + "/recovery-identity"))
        self.assertFalse(route("GET", "/api/device/" + device + "/activation-quote"))
        self.assertFalse(route("POST", "/api/admin/activate"))
        self.assertFalse(route("POST", "/api/activation-checkout/sandbox-charge"))

    def test_device_api_requires_all_routes_before_mount(self):
        from flask import Flask
        panel = Flask("panel-incomplete")
        device = Flask("device-incomplete")
        for route in ("/activation-preview", "/activation-checkout", "/api/activation-checkout/quote"):
            device.add_url_rule(route, endpoint=route, view_func=lambda: "checkout")
        flags = {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "yes",
                 "IVEPLAY_PANEL_DEVICE_API_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
                 "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes"}
        with patch.dict("os.environ", flags, clear=True), patch("firestore_device_surface.create_private_device_app", return_value=device):
            with self.assertLogs(entry.logger.name, level="WARNING"):
                entry._attach_mac_portal(panel, Mock())
        self.assertEqual(panel.test_client().post("/api/device/register").status_code, 404)

    def test_device_api_opt_in_dispatches_only_approved_routes(self):
        from flask import Flask
        panel = Flask("panel-routing")
        device = Flask("device-routing")
        @panel.route("/<path:route>", methods=["GET", "POST"])
        def panel_fallback(route):
            return "panel"
        for route in ("/activation-preview", "/activation-checkout", "/api/activation-checkout/quote",
                      "/api/device/register", "/api/device/<ident>",
                      "/activation-checkout.js", "/api/device/<ident>/activation-ticket",
                      "/api/device/<ident>/streaming-offer", "/api/device/portal-config"):
            device.add_url_rule(route, endpoint=route, view_func=lambda **kwargs: "device", methods=["GET", "POST"])
        flags = {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "yes",
                 "IVEPLAY_PANEL_DEVICE_API_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
                 "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes"}
        with patch.dict("os.environ", flags, clear=True), patch("firestore_device_surface.create_private_device_app", return_value=device):
            entry._attach_mac_portal(panel, Mock())
            http = panel.test_client()
            ident = "a" * 32
            self.assertEqual(http.post("/api/device/register").data, b"device")
            self.assertEqual(http.get("/api/device/" + ident).data, b"device")
            self.assertEqual(http.get("/api/device/portal-config").data, b"device")
            self.assertEqual(http.post("/api/device/" + ident + "/trial").data, b"panel")
            self.assertEqual(http.post("/api/device/" + ident + "/claim-code").data, b"panel")
            self.assertEqual(http.get("/api/device/register").data, b"panel")
            self.assertEqual(http.post("/api/device/" + ident + "/recovery-code").data, b"panel")
            self.assertEqual(http.post("/api/device/recover").data, b"panel")
            self.assertEqual(http.delete("/api/device/" + ident).status_code, 405)

    def test_device_api_flag_off_keeps_registration_on_panel(self):
        from flask import Flask
        panel = Flask("panel-no-device-api")
        device = Flask("device-no-device-api")
        for route in ("/activation-preview", "/activation-checkout", "/api/activation-checkout/quote"):
            device.add_url_rule(route, endpoint=route, view_func=lambda: "device")
        @panel.post("/api/device/register")
        def registration_fallback():
            return "panel"
        flags = {"IVEPLAY_PANEL_MAC_PORTAL_ENABLED": "yes",
                 "IVEPLAY_PRIVATE_REGISTRATION_ONLY": "yes",
                 "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED": "yes"}
        with patch.dict("os.environ", flags, clear=True), patch("firestore_device_surface.create_private_device_app", return_value=device):
            entry._attach_mac_portal(panel, Mock())
        self.assertEqual(panel.test_client().post("/api/device/register").data, b"panel")

    def test_disabled_is_unavailable(self):
        with patch.dict("os.environ",{},clear=True):
            http=entry.select_app().test_client()
            self.assertEqual(http.get("/health").status_code,503)
            self.assertEqual(http.get("/admin").status_code,404)

    def test_failed_preflight_does_not_load_credentials(self):
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_homologation_preflight.verify_environment",side_effect=RuntimeError("invalid")), patch("google.oauth2.service_account.Credentials.from_service_account_file") as load:
            self.assertEqual(entry.select_app().test_client().get("/health").status_code,503)
            load.assert_not_called()

    def test_expected_credentials_and_database(self):
        credentials=Mock(project_id="iveplay",service_account_email="iveplay-render@iveplay.iam.gserviceaccount.com")
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_homologation_preflight.verify_environment",return_value=("iveplay","(default)")), patch("google.oauth2.service_account.Credentials.from_service_account_file",return_value=credentials), patch("google.cloud.firestore.Client") as factory, patch("panel_hosting_entrypoint.create_panel_homologation_app") as build:
            self.assertIs(entry.build_app(),build.return_value)
            factory.assert_called_once_with(project="iveplay",database="(default)",credentials=credentials)
            build.assert_called_once_with(factory.return_value)
            build.side_effect=RuntimeError("invalid database")
            self.assertEqual(entry.select_app().test_client().get("/health").status_code,503)
            factory.return_value.close.assert_called_once()

    def test_wrong_credential_identity_never_constructs_client(self):
        for project, email in (
            ("other-project", "iveplay-render@iveplay.iam.gserviceaccount.com"),
            ("iveplay", "other@iveplay.iam.gserviceaccount.com"),
        ):
            with self.subTest(project=project, email=email):
                credentials = Mock(project_id=project, service_account_email=email)
                with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes"}, clear=True), patch("firestore_homologation_preflight.verify_environment", return_value=("iveplay", "(default)")), patch("google.oauth2.service_account.Credentials.from_service_account_file", return_value=credentials), patch("google.cloud.firestore.Client") as factory:
                    http = entry.select_app().test_client()
                    self.assertEqual(http.get("/health").status_code, 503)
                    self.assertEqual(http.get("/admin").status_code, 404)
                    factory.assert_not_called()

    def test_missing_secret_does_not_construct_client(self):
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes"}, clear=True), patch("firestore_homologation_preflight.verify_environment", return_value=("iveplay", "(default)")), patch("google.oauth2.service_account.Credentials.from_service_account_file", side_effect=FileNotFoundError), patch("google.cloud.firestore.Client") as factory:
            http = entry.select_app().test_client()
            self.assertEqual(http.get("/health").status_code, 503)
            self.assertEqual(http.get("/admin").status_code, 404)
            factory.assert_not_called()

    def test_startup_logs_category_without_exception_message(self):
        with patch.object(entry, "build_app", side_effect=RuntimeError("synthetic confidential detail")):
            with self.assertLogs(entry.logger.name, level="WARNING") as captured:
                http = entry.select_app().test_client()
            self.assertEqual(http.get("/health").status_code, 503)
            self.assertEqual(http.get("/admin").status_code, 404)
            self.assertIn("RuntimeError", " ".join(captured.output))
            self.assertNotIn("synthetic confidential detail", " ".join(captured.output))
