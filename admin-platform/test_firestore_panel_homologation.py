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
            self.assertEqual(http.get("/api/finance").status_code,403)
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
