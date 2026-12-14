import os
import unittest
from unittest.mock import Mock, patch
from flask import Flask
from mac_commercial_hosting import attach_commercial_webhook, WEBHOOK_PATH


class CommercialHostingTests(unittest.TestCase):
    def setUp(self):
        self.app=Flask("panel")
        self.app.add_url_rule("/health","health",lambda:("panel",200))
        self.client=Mock()
        self.commercial=Flask("commercial")
        self.commercial.add_url_rule(WEBHOOK_PATH,"webhook",
            lambda:("commercial",200),methods=["POST"])
        self.env={k:"yes" for k in (
            "IVEPLAY_COMMERCIAL_WEBHOOK_MOUNT_ENABLED","IVEPLAY_COMMERCIAL_MAC_ENABLED",
            "IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED","IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
            "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED","IVEPLAY_COMMERCIAL_WORKER_READY",
            "IVEPLAY_COMMERCIAL_WORKER_ENABLED")}
        for p in (
            patch.dict(os.environ,self.env,clear=True),
            patch("mac_commercial_client.create_commercial_client",return_value=self.client),
            patch("mac_commercial_webhook.create_commercial_webhook_app",return_value=self.commercial),
        ):
            m=p.start()
            self.addCleanup(p.stop)
            if getattr(m,"_mock_name",None)=="create_commercial_client":
                self.make=m
            elif getattr(m,"_mock_name",None)=="create_commercial_webhook_app":
                self.factory=m

    def test_disabled_or_worker_not_ready_preserves_panel(self):
        for flag in ("IVEPLAY_COMMERCIAL_WEBHOOK_MOUNT_ENABLED","IVEPLAY_COMMERCIAL_WORKER_READY",
                     "IVEPLAY_COMMERCIAL_WORKER_ENABLED"):
            with patch.dict(os.environ,{flag:"no"}):
                self.assertFalse(attach_commercial_webhook(self.app))
        self.make.assert_not_called()
        self.assertEqual(self.app.test_client().get("/health").data,b"panel")
        self.assertEqual(self.app.test_client().post(WEBHOOK_PATH).status_code,404)

    def test_any_missing_commercial_prerequisite_refuses_mount(self):
        for flag in self.env:
            with self.subTest(flag=flag), patch.dict(os.environ,{flag:"no"}):
                self.assertFalse(attach_commercial_webhook(self.app))
        self.make.assert_not_called()
        self.assertEqual(self.app.test_client().get("/health").data,b"panel")

    def test_only_exact_post_is_forwarded(self):
        self.assertTrue(attach_commercial_webhook(self.app))
        http=self.app.test_client()
        self.assertEqual(http.post(WEBHOOK_PATH).data,b"commercial")
        self.assertEqual(http.get(WEBHOOK_PATH).status_code,404)
        self.assertEqual(http.post(WEBHOOK_PATH+"/other").status_code,404)
        self.assertEqual(http.get("/health").data,b"panel")

    def test_failed_factory_closes_commercial_client_and_preserves_panel(self):
        self.factory.side_effect=RuntimeError("invalid")
        self.assertFalse(attach_commercial_webhook(self.app))
        self.client.close.assert_called_once()
        self.assertEqual(self.app.test_client().get("/health").data,b"panel")
