import hashlib
import os
import unittest
from unittest.mock import Mock, patch
from mac_commercial_fulfillment import fulfill_commercial_mac_event
from mac_license_transition_preflight import MacTransitionError
import test_mac_license_transition_preflight as fixtures


class CommercialFulfillmentTests(unittest.TestCase):
    def setUp(self):
        f=fixtures.FulfillmentPlanningTests("test_combined_records")
        f.setUp()
        self.f=f
        self.db=Mock(project="iveplay")
        self.tx=self.db.transaction.return_value
        self.pid=f.rows[0]["payment_id"]
        self.oid=f.rows[1]["order_id"]
        self.ident=f.rows[0]["installation_id"]
        self.key=hashlib.sha256(b"mac-production-event:evt_1").hexdigest()
        self.fid=hashlib.sha256(("mac-production:"+self.pid).encode()).hexdigest()
        order=dict(f.rows[1],status="payment_bound",customer_id="cus_test",billing_type="PIX")
        self.payment=dict(id=self.pid,status="RECEIVED",deleted=False,billingType="PIX",
                          customer="cus_test",externalReference=order["external_reference"],
                          value=20,netValue=19)
        self.docs={}
        for col,ident,row in (
            ("system","commercial_guard",dict(purpose="iveplay-commercial",project="iveplay",database="commercial",synthetic_data_only=False)),
            ("system","homologation_guard",None),
            ("commercial_mac_inbox",self.key,dict(environment="production",event="PAYMENT_RECEIVED",
                event_id="evt_1",payment_id=self.pid,order_id=self.oid,status="verified")),
            ("commercial_mac_orders",self.oid,order),
            ("commercial_mac_payment_index",self.pid,dict(order_id=self.oid)),
            ("commercial_mac_verified_evidence",self.pid,dict(f.rows[2],verified_at=f.now-1)),
            ("commercial_mac_deposits",self.pid,None),
            ("commercial_mac_receipts",self.pid,None),
            ("credit_events",self.fid,None),
            ("activation_sales",self.fid,None),
            ("installations",self.ident,f.device),
            ("credit_wallets","seller",f.credits),
            ("commercial_mac_pending",self.ident,f.pending),
            ("commercial_wallets","seller",dict(seller_id="seller",environment="production",
                currency="BRL",available_cents=1000,reserved_cents=300,revision=4)),
        ):
            doc=Mock()
            doc.get.return_value.to_dict.return_value=row
            doc.get.return_value.exists=row is not None
            self.docs[col,ident]=doc
        def collection(col):
            c=Mock()
            c.document.side_effect=lambda ident:self.docs[col,ident]
            return c
        self.notice=Mock()
        self.notice.get.return_value.to_dict.return_value=None
        self.notice.get.return_value.exists=False
        recipient=Mock()
        recipient.collection.return_value.document.return_value=self.notice
        recipients=Mock()
        recipients.document.side_effect=lambda ident: recipient if ident=="seller" else None
        self.db.collection.side_effect=lambda col: recipients if col=="notification_inboxes" else collection(col)
        self.lookup=Mock(return_value=self.payment)
        for p in (patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED":"yes"}),
                  patch("mac_commercial_fulfillment.verify_commercial_configuration",return_value=("iveplay","commercial")),
                  patch("mac_commercial_fulfillment.firestore.transactional",lambda fn:fn),
                  patch("mac_commercial_fulfillment.retrieve_commercial_mac_payment",self.lookup),
                  patch("mac_commercial_fulfillment.account_chain",return_value={"seller":f.account}),
                  patch("mac_commercial_fulfillment.time.time",return_value=f.now)):
            p.start()
            self.addCleanup(p.stop)

    def run_event(self):
        return fulfill_commercial_mac_event(self.db,self.key)

    def assert_no_writes(self):
        self.tx.update.assert_not_called()
        self.tx.create.assert_not_called()
        self.tx.delete.assert_not_called()

    def test_fulfillment_prepares_atomic_updates(self):
        self.assertEqual(self.run_event(),dict(status="fulfilled",replayed=False,
                                              expires_at=self.f.now+365*86400))
        self.lookup.assert_called_once_with(self.pid)
        self.tx.update.assert_any_call(self.docs["credit_wallets","seller"],{"balance":2})
        self.tx.update.assert_any_call(self.docs["commercial_wallets","seller"],
                                       {"available_cents":2900,"revision":5})
        self.assertEqual(self.tx.create.call_count,5)
        notice = next(call.args[1] for call in self.tx.create.call_args_list
                      if call.args[0] is self.notice)
        self.assertEqual(notice["fulfillment_id"],self.fid)
        self.assertEqual(notice["environment"],"production")
        self.assertEqual(notice["category"],"sales")
        self.assertFalse(notice["read"])
        self.assertFalse(notice["push_pending"])
        self.tx.update.assert_any_call(self.docs["commercial_mac_inbox",self.key],{
            "status":"fulfilled","expires_at":self.f.now+365*86400,
            "commercial_push_pending":True,"commercial_push_seller_id":"seller",
            "commercial_push_fulfillment_id":self.fid})
        self.tx.delete.assert_called_once_with(self.docs["commercial_mac_pending",self.ident])

    def test_existing_notice_without_fulfillment_blocks_transaction(self):
        self.notice.get.return_value.to_dict.return_value={"fulfillment_id":self.fid}
        with self.assertRaises(MacTransitionError):
            self.run_event()
        self.assert_no_writes()

    def test_disabled_never_queries_provider(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED":"no"}):
            self.assertEqual(self.run_event(),{"status":"disabled"})
        self.lookup.assert_not_called()
        self.assert_no_writes()

    def test_provider_pending_or_evidence_tampered_refuses(self):
        self.payment["status"]="PENDING"
        with self.assertRaises(MacTransitionError):
            self.run_event()
        self.payment["status"]="RECEIVED"
        self.docs["commercial_mac_verified_evidence",self.pid].get.return_value.to_dict.return_value["net_cents"]=2000
        with self.assertRaises(MacTransitionError):
            self.run_event()
        self.assert_no_writes()

    def test_homologation_guard_or_blocked_device_refuses(self):
        self.docs["system","homologation_guard"].get.return_value.exists=True
        with self.assertRaises(RuntimeError):
            self.run_event()
        self.docs["system","homologation_guard"].get.return_value.exists=False
        self.f.device["blocked"]=True
        with self.assertRaises(MacTransitionError):
            self.run_event()
        self.assert_no_writes()
