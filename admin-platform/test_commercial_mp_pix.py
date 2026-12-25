import unittest
import test_mp_activation as fx
import mp_activation as service
import mp_orders as mp
import mp_pix


class DirectPix(unittest.TestCase):
    def setUp(self):
        self.case = fx.Activation()
        self.case.setUp()
        self.calls = []
        self.code = "0002010014BR.GOV.BCB.PIX-FIXTURE-ONLY"
        self.image = "iVBORw0KGgo"+"A"*25
        self.payment = dict(id=fx.PID,reference_id="456",amount="5.00",status="action_required",
            status_detail="waiting_transfer",payment_method=dict(id="pix",type="bank_transfer",
                qr_code=self.code,qr_code_base64=self.image))

    def api(self,path,data=None,key=None):
        if path == "/users/me":
            return self.case.api(path)
        if data:
            self.calls.append((data,key))
            self.order = dict(data,id=fx.OID,status="action_required",status_detail="waiting_transfer",
                country_code="BRA",transactions={"payments":[self.payment]})
        if path == "/v1/payments/search?external_reference="+self.order["external_reference"]+"&limit=2":
            return self.page
        if path == "/v1/payments/456":
            return dict(id=456,collector_id=123,live_mode=True,status="approved",status_detail="accredited",
                payment_method_id=getattr(self,"method","pix"),
                external_reference=self.order["external_reference"],currency_id="BRL",transaction_amount=5,
                transaction_amount_refunded=0,transaction_details=dict(net_received_amount=4.95))
        return self.order

    def start(self):
        return service.begin(self.case.repo,fx.IDENT,"session",3,fx.EMAIL,"123",fx.NOW,self.api,pix=True)

    def status(self):
        return service.portal(self.case.repo,fx.IDENT,"session","123",fx.NOW,self.api)

    def test_pix_recovery_and_payment(self):
        oid,details = self.start()
        self.assertEqual(details,dict(pix_image=self.image,pix_code=self.code))
        payload = self.calls[0][0]
        self.assertEqual(payload["processing_mode"],"automatic")
        self.assertEqual(payload["transactions"]["payments"],[dict(amount="5.00",expiration_time="PT1H",
            payment_method=dict(id="pix",type="bank_transfer"))])
        self.start()
        self.assertEqual(self.status()["pix_code"],self.code)
        self.assertEqual(len(self.calls),1)
        self.assertNotIn("expires_at",self.case.device)
        self.order.update(status="processed",status_detail="accredited",total_paid_amount="5.00")
        self.payment.update(status="processed",status_detail="accredited",paid_amount="5.00")
        self.assertEqual(self.status()["status"],"fulfilled")
        self.assertEqual(self.status()["status"],"fulfilled")
        self.assertEqual(self.case.device["expires_at"],fx.NOW+90*86400)

    def test_alphanumeric_pix_reference(self):
        oid,_ = self.start()
        self.order.update(status="processed",status_detail="accredited",total_paid_amount="5.00")
        self.payment.update(status="processed",status_detail="accredited",paid_amount="5.00",
                            reference_id="123ABCD45Z")
        candidate = dict(id=456, external_reference=self.order["external_reference"])
        for rows,total in [([],0),([candidate],2),([candidate,candidate],2),
                           ([dict(candidate,external_reference="other")],1)]:
            self.page = dict(results=rows,paging=dict(total=total))
            self.assertRaises(mp.Unavailable,self.status)
        self.page = dict(results=[candidate],paging=dict(total=1))
        self.method = "other"
        self.assertRaises(mp.Unavailable,self.status)
        self.assertNotIn("expires_at",self.case.device)
        self.method = "pix"
        for now in (fx.NOW,fx.NOW+60):
            self.assertEqual(service.reconcile(self.case.repo,oid,"123",now,self.api),"fulfilled")
        self.assertEqual(self.case.device["expires_at"],fx.NOW+90*86400)
        self.assertEqual(len(self.calls),1)

    def test_invalid_and_async(self):
        self.start()
        self.order.update(status="processing")
        self.assertNotIn("pix_code",self.status())
        self.order.update(status="action_required",user_id=999)
        self.assertRaises(mp.Unavailable,self.status)
        self.order.update(user_id=123)
        self.payment["amount"]="20.00"
        self.assertRaises(mp.Unavailable,self.status)

    def test_old_unbound_only(self):
        def fail(*args):
            raise TimeoutError()
        self.assertRaises(TimeoutError,service.begin,self.case.repo,fx.IDENT,"session",3,fx.EMAIL,"123",fx.NOW,fail)
        self.assertEqual(self.status()["status"],"ready")
        self.start()
        self.assertEqual(self.status()["pix_code"],self.code)

    def test_existing_bound_untouched(self):
        self.case.begin()
        self.start()
        self.assertFalse(self.calls)
