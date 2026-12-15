import unittest
from unittest.mock import Mock,patch
from commercial_browser_handoff import CommercialBrowserRepository
from mac_license_transition_preflight import MacTransitionError

class ReceiptStatusTests(unittest.TestCase):
    def setUp(self):
        self.repo=CommercialBrowserRepository(Mock(),clock=lambda:1000)
        self.tx=Mock()
        self.repo._run=lambda fn:fn(self.tx)
        self.ident="a"*32
        self.oid="b"*64
        self.pid="pay_test"
        self.order=dict(order_id=self.oid,installation_id=self.ident,seller_id="seller",
            status="fulfilled",payment_id=self.pid,environment="production",fulfilled_expires_at=2000,
            plan_months=3,duration_days=90,amount_cents=500,external_reference="iveplay-mac-"+self.oid)
        self.device=dict(license_kind="paid",expires_at=2000)
        self.receipt={k:v for k,v in self.order.items() if k not in ("status","fulfilled_expires_at")}
        self.receipt.update(verified=True,verified_payment_id=self.pid,access_granted=True,wallet_credited=True,
                            gross_cents=500,net_cents=400,provider_fee_cents=100)
        self.repo._rows=Mock(return_value=(Mock(),self.order,self.device,None))
        self.docs={}
        for col,row in (("commercial_mac_receipts",self.receipt),("commercial_mac_payment_index",{"order_id":self.oid})):
            doc=Mock()
            doc.get.return_value.to_dict.return_value=row
            self.docs[col]=doc
        p=patch("commercial_browser_handoff.ref",side_effect=lambda client,col,key:self.docs[col])
        p.start()
        self.addCleanup(p.stop)
    def status(self):
        return self.repo.read_status(self.oid,self.ident,"c"*43)
    def test_settled_receipt_grants_access(self):
        self.assertEqual(self.status(),dict(order_id=self.oid,status="fulfilled",expires_at=2000,access_granted=True))
        self.tx.update.assert_not_called()
    def test_expired_license_not_granted(self):
        self.order["fulfilled_expires_at"]=900
        self.device["expires_at"]=900
        self.assertFalse(self.status()["access_granted"])
    def test_pending_never_grants(self):
        self.order["status"]="payment_bound"
        self.repo._rows.return_value=(Mock(),self.order,self.device,{"order_id":self.oid})
        self.assertFalse(self.status()["access_granted"])
    def test_unverified_receipt_refused(self):
        for key in ("verified","access_granted","wallet_credited"):
            self.receipt[key]=False
            with self.assertRaises(MacTransitionError):
                self.status()
            self.receipt[key]=True
    def test_receipt_binding_mismatch(self):
        for key,value in (("verified_payment_id","pay_other"),("installation_id","d"*32),
                          ("amount_cents",1000),("duration_days",180),("seller_id","other")):
            old=self.receipt[key]
            self.receipt[key]=value
            with self.assertRaises(MacTransitionError):
                self.status()
            self.receipt[key]=old
    def test_invalid_financial_evidence_refused(self):
        self.receipt["net_cents"]=501
        with self.assertRaises(MacTransitionError):
            self.status()
    def test_wrong_payment_index_refused(self):
        self.docs["commercial_mac_payment_index"].get.return_value.to_dict.return_value={"order_id":"e"*64}
        with self.assertRaises(MacTransitionError):
            self.status()
