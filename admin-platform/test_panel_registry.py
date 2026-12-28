import os
import unittest
from unittest.mock import patch
from flask import Flask
from google.cloud import firestore
import panel_registry as registry


class RuntimeTest(unittest.TestCase):
    def test_no_customer_emulator_or_mixed_store(self):
        with patch.dict(os.environ,dict(RENDER_SERVICE_ID=registry.SERVICE,
            IVEPLAY_HOMOLOGATION_WRITE_TEST="no",IVEPLAY_COMMERCIAL_MAC_ENABLED="yes",
            IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT="production",
            IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT="iveplay-fbbac",
            IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE="(default)"),clear=True):
            self.assertEqual(registry.environment(),("iveplay","(default)"))
            for key,bad in (("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT","iveplay"),
                            ("FIRESTORE_EMULATOR_HOST","localhost:9000"),
                            ("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT","sandbox"),
                            ("RENDER_SERVICE_ID","other")):
                with patch.dict(os.environ,{key:bad}):
                    with self.assertRaises(RuntimeError):
                        registry.environment()

    def test_customer_paths(self):
        app=Flask(__name__)
        @app.route("/<path:rest>",methods=["GET","POST"])
        def any_path(rest):
            return "internal"
        registry.protect(app)
        h=app.test_client()
        for path in ("/activation-preview","/activation-checkout","/activation-visual"):
            r=h.get(path+"?secret=never")
            self.assertEqual(r.status_code,302)
            self.assertTrue(r.location.startswith("/commercial-activation"))
            self.assertNotIn("secret",r.location)
        for path in ("/api/activation-checkout/sandbox-charge","/api/asaas/sandbox/webhook",
                "/api/founder/asaas/test-customer","/api/panel-sale/offers","/panel-sale/abc",
                "/api/founder/drive/pilot-test","/api/founder/setup","/api/panel-invites"):
            self.assertEqual(h.get(path).status_code,404)
            self.assertEqual(h.post(path).status_code,404)
        for path in ("/api/device/register","/api/streaming/mobile","/api/commercial/mac/ticket",
                     "/commercial-activation","/api/support","/api/clients","/api/founder/sigma/issue"):
            self.assertEqual(h.get(path).status_code,200)

    @unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"emulator only")
    def test_cutover_preserves_records(self):
        from uuid import uuid4
        db=firestore.Client(project="demo-reg-"+uuid4().hex[:10])
        self.addCleanup(db.close)
        class Registry:
            project="iveplay"
            _database_string="projects/iveplay/databases/(default)"
            collection=db.collection
            transaction=db.transaction
        client=Registry()
        system=db.collection("system")
        system.document("homologation_guard").set(registry.SOURCE)
        system.document("private_pilot_budget_v1").set({"enabled":True,"remaining":2000})
        system.document("super_admin").set({"account_id":"owner"})
        db.collection("accounts").document("owner").set({"role":"super_admin","status":"active"})
        device=db.collection("installations").document("one")
        device.set({"expires_at":1900000000,"license_kind":"paid"})
        initial=device.get().update_time
        with self.assertRaises(RuntimeError): registry.check(client)
        self.assertEqual(registry.check(client, transition=True),"transition")
        system.document("commercial_guard").set({"x":1})
        with patch("panel_registry.environment"):
            with self.assertRaises(RuntimeError): registry.transition_guard(client)
            self.assertTrue(system.document("homologation_guard").get().exists)
            system.document("commercial_guard").delete()
            registry.transition_guard(client)
            registry.transition_guard(client)
        self.assertEqual(registry.check(client,transition=False),"production")
        self.assertFalse(system.document("homologation_guard").get().exists)
        self.assertEqual(system.document(registry.HISTORY).get().to_dict()["before"],registry.SOURCE)
        self.assertEqual(device.get().update_time,initial)
        self.assertEqual(system.document("private_pilot_budget_v1").get().to_dict()["remaining"],2000)
        system.document("homologation_guard").set(registry.SOURCE)
        with self.assertRaises(RuntimeError): registry.check(client)

    def test_legacy_device_settings_never_advertise_demo(self):
        from unittest.mock import Mock
        from firestore_device_surface import _build_device_app
        app=_build_device_app(Mock(),persistent=True,private=True,enrollment_hash=None,
                   app_check_verifier=lambda _:False,registration_only=True)
        with patch.dict(os.environ, {"RENDER_SERVICE_ID":registry.SERVICE,
                "IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED":"yes"}):
            cfg=app.test_client().get("/api/device/portal-config").get_json()
            self.assertEqual(cfg["portal_url"],"https://iveplay-painel-homologacao.onrender.com/commercial-activation")
            self.assertTrue(cfg["app_check_registration_required"])
            self.assertTrue(cfg["automatic_registration_enabled"])
            self.assertFalse(cfg["customer_trial_preview_enabled"])

    def test_sandbox_entitlement_cannot_grant_access(self):
        import firestore_devices
        with patch.dict(os.environ, {"RENDER_SERVICE_ID":registry.SERVICE,
                "IVEPLAY_HOSTED_MAC_SANDBOX_TEST_ACCESS_ENABLED":"yes",
                "IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID":"test"}):
            state={"active":False}
            self.assertIs(firestore_devices._hosted_sandbox_test_state(None,None,
                "test",{},0,state),state)
