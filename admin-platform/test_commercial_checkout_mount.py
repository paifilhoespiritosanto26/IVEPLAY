import os
import unittest
from unittest.mock import Mock,patch
from flask import Flask
from commercial_checkout_http import FLAGS,PREFIX
from commercial_checkout_mount import attach_commercial_checkout,allowed

class MountTests(unittest.TestCase):
    def setUp(self):
        env={k:"yes" for k in FLAGS}
        env.update(IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT="production",
                   IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED="yes")
        p=patch.dict(os.environ,env,clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.panel=Flask("panel")
        self.panel.add_url_rule("/health","health",lambda:"panel")
        self.panel.add_url_rule("/activation-checkout","sandbox",lambda:"sandbox")
        self.worker=Mock()
        self.panel.extensions["iveplay_commercial_scheduler"]=self.worker
        self.commercial=Flask("commercial")
        self.commercial.add_url_rule("/commercial-activation","portal",lambda:"commercial")
        self.commercial.add_url_rule(PREFIX+"/status","status",lambda:"status",methods=["POST"])
        self.factory=Mock(return_value=self.commercial)
        p=patch("commercial_checkout_mount.create_commercial_checkout_app",self.factory)
        p.start()
        self.addCleanup(p.stop)

    def test_disabled_never_constructs(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED":"no"}):
            self.assertFalse(attach_commercial_checkout(self.panel))
        self.factory.assert_not_called()

    def test_requires_existing_worker(self):
        self.panel.extensions.clear()
        self.assertFalse(attach_commercial_checkout(self.panel))
        self.factory.assert_not_called()

    def test_reuses_guarded_client_and_readiness(self):
        self.assertTrue(attach_commercial_checkout(self.panel))
        args=self.factory.call_args
        self.assertIs(args.args[0].client,self.worker.client)
        self.assertEqual(args.kwargs["ready"],self.worker.ready)

    def test_preserves_panel_and_sandbox(self):
        self.assertTrue(attach_commercial_checkout(self.panel))
        http=self.panel.test_client()
        self.assertEqual(http.get("/health").data,b"panel")
        self.assertEqual(http.get("/activation-checkout").data,b"sandbox")
        self.assertEqual(http.get("/commercial-activation").data,b"commercial")
        self.assertEqual(http.post(PREFIX+"/status").data,b"status")

    def test_exact_allowlist(self):
        for method,path in (("GET",PREFIX+"/status"),("POST","/commercial-activation"),
                            ("POST",PREFIX+"/other"),("GET","/commercial-activation/assets/secret.png"),
                            ("POST","/api/activation-checkout/sandbox-charge")):
            self.assertFalse(allowed(method,path))
        for name in ("ticket","redeem","order","charge","qr","status"):
            self.assertTrue(allowed("POST",PREFIX+"/"+name))
        self.assertTrue(allowed("HEAD","/commercial-activation"))

    def test_duplicate_mount_refused(self):
        self.assertTrue(attach_commercial_checkout(self.panel))
        self.assertFalse(attach_commercial_checkout(self.panel))
        self.factory.assert_called_once()

    def test_factory_failure_preserves_panel(self):
        self.factory.side_effect=RuntimeError("secret")
        self.assertFalse(attach_commercial_checkout(self.panel))
        self.assertEqual(self.panel.test_client().get("/health").data,b"panel")

    def test_runtime_switch_off(self):
        self.assertTrue(attach_commercial_checkout(self.panel))
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED":"no"}):
            http=self.panel.test_client()
            self.assertEqual(http.get("/commercial-activation").status_code,503)
            self.assertEqual(http.get("/health").data,b"panel")
