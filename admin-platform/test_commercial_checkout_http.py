import os
import unittest
from unittest.mock import Mock,patch
from commercial_checkout_http import create_commercial_checkout_app,FLAGS,PREFIX
from asaas_payment_reconciliation import ReconciliationError

class CheckoutHTTPTests(unittest.TestCase):
    def setUp(self):
        env={k:"yes" for k in FLAGS}
        env.update(IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT="production",
            IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED="yes",IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED="yes")
        for p in (patch.dict(os.environ,env,clear=True),patch("mac_commercial_pix_transport._key")):
            p.start()
            self.addCleanup(p.stop)
        self.repo=Mock()
        self.checkout=Mock()
        self.ready=Mock(return_value=True)
        self.app=create_commercial_checkout_app(self.repo,ready=self.ready,checkout=self.checkout,clock=lambda:1000)
        self.http=self.app.test_client()
        self.ident="a"*32
        self.oid="b"*64
        self.token="c"*43
        self.data={"installation_id":self.ident,"order_id":self.oid}
    def post(self,path,data=None,token=None):
        return self.http.post(PREFIX+path,json=self.data if data is None else data,
            headers={"Authorization":"Bearer "+(self.token if token is None else token)})
    def test_ticket_requires_device_key(self):
        self.repo.issue_ticket.return_value={"ticket":"d"*43}
        data={"installation_id":self.ident}
        self.assertEqual(self.post("/ticket",data).status_code,409)
        self.assertEqual(self.post("/ticket",data,"e"*64).status_code,201)
        self.repo.issue_ticket.assert_called_once_with(self.ident,"e"*64)
    def test_redeem_validated(self):
        self.repo.redeem_ticket.return_value={"checkout_token":self.token}
        self.assertEqual(self.post("/redeem",{"ticket":"bad"}).status_code,409)
        self.assertEqual(self.post("/redeem",{"ticket":"d"*43}).status_code,200)
        self.repo.redeem_ticket.assert_called_once_with("d"*43)
    def test_order_price_cannot_be_supplied(self):
        self.repo.stage.return_value={"order_id":self.oid}
        data={"installation_id":self.ident,"plan_months":3}
        self.assertEqual(self.post("/order",dict(data,amount_cents=1)).status_code,409)
        self.assertEqual(self.post("/order",dict(data,plan_months=True)).status_code,409)
        self.assertEqual(self.post("/order",data).status_code,201)
        self.repo.stage.assert_called_once_with(self.ident,self.token,3,now=1000)
    def test_charge_blocked_until_worker_ready(self):
        self.ready.return_value=False
        self.assertEqual(self.post("/charge").status_code,503)
        self.checkout.charge.assert_not_called()
    def test_charge_never_grants_access(self):
        self.checkout.charge.return_value={"order_id":self.oid,"status":"payment_bound","access_granted":True}
        result=self.post("/charge")
        self.assertEqual(result.status_code,200)
        self.assertFalse(result.json["access_granted"])
        self.checkout.charge.assert_called_once_with(self.oid,self.ident,self.token)
    def test_qr_and_status_use_session(self):
        self.checkout.read_qr.return_value={"payload":"fixture"}
        self.repo.read_status.return_value={"access_granted":False}
        for path in ("/qr","/status"):
            self.assertEqual(self.post(path,token="d"*64).status_code,409)
            self.assertEqual(self.post(path).status_code,200)
        self.checkout.read_qr.assert_called_once_with(self.oid,self.ident,self.token)
        self.repo.read_status.assert_called_once_with(self.oid,self.ident,self.token)
    def test_uncertain_charge_sanitized(self):
        self.checkout.charge.side_effect=ReconciliationError("private secret")
        result=self.post("/charge")
        self.assertEqual(result.status_code,409)
        self.assertNotIn(b"private",result.data)
        self.checkout.charge.assert_called_once()
    def test_disabled_runtime_no_operations(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_BROWSER_HTTP_ENABLED":"no"}):
            self.assertEqual(self.post("/charge").status_code,503)
            self.checkout.charge.assert_not_called()
            with self.assertRaises(RuntimeError):
                create_commercial_checkout_app(self.repo,ready=self.ready)

    def test_resume_requires_session_and_ready_worker(self):
        self.checkout.recover_known_charge.return_value={"order_id":self.oid,"status":"payment_bound","access_granted":True}
        self.assertEqual(self.post("/resume",token="e"*64).status_code,409)
        self.ready.return_value=False
        self.assertEqual(self.post("/resume").status_code,503)
        self.ready.return_value=True
        result=self.post("/resume")
        self.assertEqual(result.status_code,200)
        self.assertFalse(result.json["access_granted"])
        self.checkout.recover_known_charge.assert_called_once_with(self.oid,self.ident,self.token)
        self.checkout.charge.assert_not_called()
