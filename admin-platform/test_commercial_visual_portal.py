import os
import unittest
from unittest.mock import Mock,patch
from commercial_checkout_http import create_commercial_checkout_app,FLAGS,PREFIX

class PortalVisualTests(unittest.TestCase):
    def setUp(self):
        env={k:"yes" for k in FLAGS}
        env["IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT"]="production"
        p=patch.dict(os.environ,env,clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.repo=Mock()
        self.http=create_commercial_checkout_app(self.repo,ready=lambda:False).test_client()

    def test_portal_has_plans_and_security_headers(self):
        with self.http.get("/commercial-activation") as res:
            self.assertEqual(res.status_code,200)
            for price in (b"R$ 5",b"R$ 10",b"R$ 20"):
                self.assertIn(price,res.data)
            self.assertIn(b"id=\"deviceMac\"",res.data)
            self.assertIn("frame-ancestors 'none'",res.headers["Content-Security-Policy"])
            self.assertEqual(res.headers["Cache-Control"],"no-store")

    def test_script_and_approved_assets(self):
        for path in ("/commercial-activation.js","/commercial-activation/assets/logo.png","/commercial-activation/assets/background.png"):
            with self.http.get(path) as res:
                self.assertEqual(res.status_code,200)
        self.assertEqual(self.http.get("/commercial-activation/assets/other.png").status_code,404)

    def test_ticket_returns_only_commercial_path(self):
        self.repo.issue_ticket.return_value={"ticket":"a"*43,"expires_at":1234}
        res=self.http.post(PREFIX+"/ticket",json={"installation_id":"b"*32},
            headers={"Authorization":"Bearer "+"c"*64})
        self.assertEqual(res.status_code,201)
        self.assertEqual(res.json["portal_path"],"/commercial-activation#"+"a"*43)

    def test_disabled_portal_unavailable(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_BROWSER_HTTP_ENABLED":"no"}):
            self.assertEqual(self.http.get("/commercial-activation").status_code,503)
        self.repo.assert_not_called()
