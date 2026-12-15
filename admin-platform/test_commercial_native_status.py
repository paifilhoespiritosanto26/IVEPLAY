import os
import unittest
from unittest.mock import Mock,patch
from commercial_browser_handoff import CommercialBrowserRepository
from commercial_checkout_http import create_commercial_checkout_app,FLAGS,PREFIX
from commercial_checkout_mount import allowed
from mac_license_transition_preflight import MacTransitionError

class NativeStatusTests(unittest.TestCase):
    def setUp(self):
        self.repo=CommercialBrowserRepository(Mock(),clock=lambda:1000)
        self.tx=Mock()
        self.repo._run=lambda fn:fn(self.tx)
        self.ident="a"*32
        self.key="b"*64
        self.row=dict(app="pro",mac="02:01:02:03:04:05",blocked=False,
                      license_kind="paid",expires_at=2000,trial_started_at=500)
        p=patch("commercial_browser_handoff.authenticated_device",return_value=(Mock(),self.row))
        self.auth=p.start()
        self.addCleanup(p.stop)
    def read(self):
        return self.repo.read_native_status(self.ident,self.key)
    def test_paid_license_active(self):
        self.assertTrue(self.read()["active"])
        self.auth.assert_called_once_with(self.repo.client,self.tx,self.ident,self.key)
        self.tx.update.assert_not_called()
    def test_expired_paid_license_inactive(self):
        self.row["expires_at"]=999
        self.assertFalse(self.read()["active"])
    def test_blocked_or_retired_refused(self):
        for field in ("blocked","retired","archived_at","recovery_pending"):
            with self.subTest(field=field):
                self.row[field]=True
                with self.assertRaises(MacTransitionError):
                    self.read()
                self.row[field]=False
    def test_permanent_founder_requires_authorization(self):
        self.row.update(license_kind="founder_permanent",expires_at=None)
        self.assertFalse(self.read()["active"])
        self.row.update(founder_authorized_at=500,founder_authorization_source="admin_verified_v1")
        self.assertTrue(self.read()["active"])
    def test_invalid_expiry_refused(self):
        self.row["expires_at"]=True
        with self.assertRaises(MacTransitionError):
            self.read()
    def test_native_http_uses_device_key_not_browser_token(self):
        env={k:"yes" for k in FLAGS}
        env["IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT"]="production"
        repo=Mock()
        repo.read_native_status.return_value={"active":True}
        with patch.dict(os.environ,env,clear=True):
            http=create_commercial_checkout_app(repo,ready=lambda:False).test_client()
            path=PREFIX+"/device-status"
            body={"installation_id":self.ident}
            self.assertEqual(http.post(path,json=body,headers={"Authorization":"Bearer "+"x"*43}).status_code,409)
            self.assertEqual(http.post(path,json=body,headers={"Authorization":"Bearer "+self.key}).status_code,200)
            repo.read_native_status.assert_called_once_with(self.ident,self.key)
    def test_exact_route_only(self):
        self.assertTrue(allowed("POST",PREFIX+"/device-status"))
        self.assertFalse(allowed("GET",PREFIX+"/device-status"))
        self.assertFalse(allowed("POST","/api/device/"+self.ident))
