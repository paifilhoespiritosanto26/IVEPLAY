import unittest
from unittest.mock import Mock, patch
from firestore_panel_homologation import create_panel_homologation_app

class PanelHomologationTests(unittest.TestCase):
    def test_default_refuses_startup(self):
        with patch.dict("os.environ",{},clear=True):
            with self.assertRaises(RuntimeError):
                create_panel_homologation_app(Mock())

    def test_emulator_cannot_start_real_preview(self):
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes","FIRESTORE_EMULATOR_HOST":"localhost:8080"},clear=True):
            with self.assertRaises(RuntimeError):
                create_panel_homologation_app(Mock())

    def test_database_guard_required(self):
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_panel_homologation.verify_private_database",side_effect=RuntimeError("Invalid guard")):
            with self.assertRaises(RuntimeError):
                create_panel_homologation_app(Mock())

    def test_route_scope_and_authentication(self):
        db=Mock()
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"},clear=True), patch("firestore_panel_homologation.verify_private_database") as guard:
            http=create_panel_homologation_app(db).test_client()
            guard.assert_called_once_with(db)
            self.assertEqual(http.get("/health").json["mode"],"panel-homologation")
            self.assertEqual(http.get("/admin").status_code,200)
            self.assertEqual(http.get("/api/me").status_code,403)
            self.assertEqual(http.get("/api/clients").status_code,403)
            self.assertEqual(http.post("/api/clients/"+"a"*32+"/reactivation-preview", json={"months":6}).status_code,403)
            self.assertEqual(http.get("/api/finance").status_code,403)
            self.assertEqual(http.get("/api/founder/asaas/test-charge-config").status_code,403)
            self.assertEqual(http.post("/api/founder/asaas/test-pix-qr",json={"payment_id":"pay_test"}).status_code,403)
            self.assertEqual(http.post("/api/founder/asaas/test-charge",json={"confirm":"CREATE_SANDBOX_PIX","request_id":"a"*32}).status_code,403)
            for method,path in (
                ("POST","/api/device/register"),
                ("POST","/api/wallet/withdrawals"),
                ("POST","/api/credits/transfer"),
                ("POST","/api/clients/"+"a"*32+"/activate"),
                ("POST","/api/panel-sale/orders"),
                ("GET","/api/streaming/supplier-draft"),
                ("GET","/api/wallet"),
                ("GET","/"),
            ):
                self.assertEqual(http.open(path,method=method,json={}).status_code,404,path)
            db.collection.assert_not_called()

    def test_annual_activation_opt_in_preserves_auth_and_route_isolation(self):
        db = Mock()
        path = "/api/clients/" + "a" * 32
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes", "IVEPLAY_PANEL_ANNUAL_ACTIVATION_ENABLED": "yes"}, clear=True), patch("firestore_panel_homologation.verify_private_database"):
            http = create_panel_homologation_app(db).test_client()
            self.assertEqual(http.post(path + "/activate", json={}).status_code, 403)
            for suffix in ("/recover-installation", "/transfer-license", "/transfer-license-request-preview"):
                self.assertEqual(http.post(path + suffix, json={}).status_code, 404)
            self.assertEqual(http.patch(path, json={"blocked": False}).status_code, 404)
            self.assertEqual(http.post("/api/panel-sale/orders", json={}).status_code, 404)
            db.collection.assert_not_called()

    def test_mac_transfer_opt_in_requires_auth_and_does_not_enable_recovery(self):
        db = Mock()
        path = "/api/clients/" + "a" * 32
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes"}, clear=True), patch("firestore_panel_homologation.verify_private_database"):
            http = create_panel_homologation_app(db).test_client()
            self.assertEqual(http.post(path + "/transfer-license", json={}).status_code, 404)
            with patch.dict("os.environ", {"IVEPLAY_PANEL_MAC_TRANSFER_ENABLED": "yes"}):
                self.assertEqual(http.post(path + "/transfer-license", json={}).status_code, 403)
                for suffix in ("/recover-installation", "/transfer-license-request-preview", "/activate"):
                    self.assertEqual(http.post(path + suffix, json={}).status_code, 404)
                self.assertEqual(http.get("/api/clients/recovery-requests-preview").status_code, 404)
            db.collection.assert_not_called()

    def test_founder_setup_requires_valid_temporary_authorization(self):
        import hashlib
        import time
        from firestore_auth import AuthError
        code = "a" * 64
        payload = {"code": code, "username": "founder_test", "email": "founder@example.invalid", "password": "synthetic-password-123", "confirm_password": "synthetic-password-123"}
        db = Mock()
        with patch.dict("os.environ", {"IVEPLAY_PRIVATE_PANEL_PREVIEW": "yes"}, clear=True), patch("firestore_panel_homologation.verify_private_database"), patch("firestore_auth.bootstrap") as bootstrap:
            http = create_panel_homologation_app(db).test_client()
            self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 404)
            with patch.dict("os.environ", {"IVEPLAY_FOUNDER_SETUP_HASH": hashlib.sha256(code.encode()).hexdigest(), "IVEPLAY_FOUNDER_SETUP_EXPIRES": str(int(time.time())-1)}):
                self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 404)
            with patch.dict("os.environ", {"IVEPLAY_FOUNDER_SETUP_HASH": hashlib.sha256(code.encode()).hexdigest(), "IVEPLAY_FOUNDER_SETUP_EXPIRES": str(int(time.time())+600)}):
                self.assertEqual(http.post("/api/founder/setup", json=dict(payload, code="b"*64)).status_code, 403)
                self.assertEqual(http.post("/api/founder/setup", json=dict(payload, email=None)).status_code, 400)
                self.assertEqual(http.post("/api/founder/setup", json=dict(payload, confirm_password="different")).status_code, 400)
                bootstrap.assert_not_called()
                self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 201)
                bootstrap.assert_called_once_with(db, payload["username"], payload["password"], require_new=True, email=payload["email"])
                bootstrap.side_effect = AuthError("Founder already configured")
                self.assertEqual(http.post("/api/founder/setup", json=payload).status_code, 403)
            db.collection.assert_not_called()
