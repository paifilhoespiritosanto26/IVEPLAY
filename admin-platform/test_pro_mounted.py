"""Exercise the two WSGI apps together without Firebase, API tokens or billing."""
import os
import unittest
from unittest.mock import patch, Mock
from flask import Flask
import firestore_device_surface as surface
import panel_hosting_entrypoint as entry
# Same host asserted by the mounted portal contract; no external helper needed.
HOST = "https://iveplay-painel-homologacao.onrender.com"


class Mounted(unittest.TestCase):
    def setUp(self):
        flags = {name: "yes" for name in (
            "IVEPLAY_PANEL_MAC_PORTAL_ENABLED", "IVEPLAY_PANEL_DEVICE_API_ENABLED",
            "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED", "IVEPLAY_PRIVATE_REGISTRATION_ONLY",
            "IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED", "IVEPLAY_PRIVATE_PAID_VISUAL_PORTAL_ENABLED")}
        self.enterContext(patch.dict(os.environ,flags,clear=True))
        self.db = Mock()
        self.device = surface._build_device_app(self.db, persistent=True, private=True,
            registration_only=True, enrollment_hash=None, app_check_verifier=lambda token: False)
        self.panel = Flask("test-panel")
        self.panel.add_url_rule("/<path:path>", "fallback", lambda path:"panel", methods=["GET","POST"])
        self.enterContext(patch.object(surface,"create_private_device_app",return_value=self.device))

    def test_static_and_config(self):
        entry._attach_mac_portal(self.panel,self.db)
        http = self.panel.test_client()
        data = http.get("/api/device/portal-config").get_json()
        self.assertEqual(data["portal_url"], HOST+"/activation-preview")
        self.assertTrue(data["app_check_registration_required"])
        for path in ("/activation-preview","/activation-checkout","/activation-checkout.js"):
            with http.get(path) as response:
                self.assertEqual(response.status_code,200,path)
                self.assertGreater(len(response.data),100,path)
        self.assertFalse(self.db.mock_calls)

    def test_panel_keeps_financial_and_notification_routes(self):
        entry._attach_mac_portal(self.panel,self.db)
        http = self.panel.test_client()
        for path in ("/api/wallet","/api/notifications","/api/admin/apps","/api/login",
                     "/api/asaas/webhook","/health","/api/device/recover"):
            self.assertEqual(http.get(path).data,b"panel")
            self.assertEqual(http.post(path).data,b"panel")
        self.assertFalse(self.db.mock_calls)

    def test_missing_ticket_preserves_panel(self):
        rules = [r for r in self.device.url_map.iter_rules() if not r.rule.endswith("/activation-ticket")]
        with patch.object(self.device.url_map,"iter_rules",return_value=iter(rules)):
            entry._attach_mac_portal(self.panel,self.db)
        self.assertEqual(self.panel.test_client().get("/api/device/portal-config").data,b"panel")

    def test_founder_status_via_mounted_api(self):
        entry._attach_mac_portal(self.panel,self.db)
        now = 1800000000
        row = dict(app="pro", mac="02:AA:BB:CC:DD:EE", blocked=False, expires_at=None,
                   license_kind="founder_permanent", founder_authorized_at=now-1,
                   founder_authorization_source="admin_verified_v1")
        with patch.object(surface,"reserve",return_value=(True,0)), \
             patch.object(surface.PersistentPilotBudget,"reserve",return_value=True), \
             patch.object(surface.devices,"status",return_value=surface.devices.state(row,now)) as status:
            ident = "b"*32
            key = "a"*64
            response = self.panel.test_client().get("/api/device/"+ident,
                headers={"Authorization":"Bearer "+key})
            self.assertEqual(response.status_code,200)
            status.assert_called_once_with(self.db,ident,key)
            self.assertTrue(response.json["active"])
            self.assertIsNone(response.json["expires_at"])
            self.assertNotIn("founder_authorization_source",response.json)
