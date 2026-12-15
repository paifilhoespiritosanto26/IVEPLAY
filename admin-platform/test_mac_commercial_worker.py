import os
import hashlib
import unittest
from unittest.mock import Mock, patch
from mac_commercial_worker import process_commercial_inbox


class CommercialWorkerTests(unittest.TestCase):
    def setUp(self):
        self.db=Mock()
        self.collection=self.db.collection.return_value
        self.query=self.collection.where.return_value.order_by.return_value
        self.pending=Mock(id="a"*64)
        self.verified=Mock(id="b"*64)
        self.query.limit.return_value.stream.side_effect=[[self.pending],[self.verified]]
        self.reconcile=Mock(return_value={"status":"verified"})
        self.fulfill=Mock(return_value={"status":"fulfilled"})
        for p in (
            patch.dict(os.environ,dict({k:"yes" for k in (
                "IVEPLAY_COMMERCIAL_WORKER_ENABLED",
                "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
                "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED")},IVEPLAY_COMMERCIAL_FCM_ENABLED="no")),
            patch("mac_commercial_worker.verify_commercial_configuration"),
            patch("mac_commercial_worker.reconcile_commercial_mac_event",self.reconcile),
            patch("mac_commercial_worker.fulfill_commercial_mac_event",self.fulfill),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_both_stages(self):
        result=process_commercial_inbox(self.db,limit=1)
        self.assertEqual(result["counts"],{"fulfilled":2})
        self.assertEqual(result["cursors"],{"pending_verification":self.pending.id,"verified":self.verified.id})
        self.reconcile.assert_called_once_with(self.db,self.pending.id)
        self.fulfill.assert_any_call(self.db,self.pending.id)
        self.fulfill.assert_any_call(self.db,self.verified.id)

    def test_disabled_never_reads(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_WORKER_ENABLED":"no"}):
            self.assertEqual(process_commercial_inbox(self.db),{"status":"disabled"})
        self.db.collection.assert_not_called()

    def test_failed_reconciliation_does_not_stop_other_event(self):
        self.reconcile.side_effect=RuntimeError("temporary")
        result=process_commercial_inbox(self.db,limit=1)
        self.assertEqual(result["counts"],{"retry":1,"fulfilled":1})
        self.fulfill.assert_called_once_with(self.db,self.verified.id)

    def test_unverified_payment_never_fulfills(self):
        self.reconcile.return_value={"status":"not_verified"}
        result=process_commercial_inbox(self.db)
        self.assertEqual(result["counts"],{"not_verified":1,"fulfilled":1})
        self.fulfill.assert_called_once_with(self.db,self.verified.id)

    def test_cursor_bounds(self):
        with self.assertRaises(ValueError):
            process_commercial_inbox(self.db,limit=26)
        with self.assertRaises(ValueError):
            process_commercial_inbox(self.db,{"verified":"bad/path"})
        self.db.collection.assert_not_called()


    def push_row(self):
        pid,eid="pay_test","evt_test"
        fid=hashlib.sha256(("mac-production:"+pid).encode()).hexdigest()
        row=Mock(id=hashlib.sha256(("mac-production-event:"+eid).encode()).hexdigest())
        row.to_dict.return_value=dict(commercial_push_pending=True,environment="production",
            status="fulfilled",event="PAYMENT_RECEIVED",payment_id=pid,event_id=eid,
            commercial_push_seller_id="seller",commercial_push_fulfillment_id=fid)
        self.query.limit.return_value.stream.side_effect=[[self.pending],[self.verified],[row]]
        return row,fid

    def test_completed_sales_queue_push_separately(self):
        row,fid=self.push_row()
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FCM_ENABLED":"yes"}),patch(
                "mac_commercial_worker.dispatch_commercial_sale_notice",
                return_value={"status":"accepted","sent":1}) as dispatch:
            result=process_commercial_inbox(self.db,limit=1)
        self.assertEqual(result["counts"],{"fulfilled":2})
        self.assertEqual(result["push_counts"],{"accepted":1})
        self.assertEqual(result["cursors"]["commercial_push_pending"],row.id)
        dispatch.assert_called_once_with(self.db,"seller",fid)
        row.reference.update.assert_called_once_with({"commercial_push_pending":False,
                                                      "commercial_push_result":"accepted"})

    def test_push_failure_keeps_queue_and_financial_result(self):
        row,_=self.push_row()
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FCM_ENABLED":"yes"}),patch(
                "mac_commercial_worker.dispatch_commercial_sale_notice",
                side_effect=RuntimeError("temporary")):
            result=process_commercial_inbox(self.db,limit=1)
        self.assertEqual(result["counts"],{"fulfilled":2})
        self.assertEqual(result["push_counts"],{"retry":1})
        row.reference.update.assert_not_called()

    def test_invalid_push_event_never_dispatches(self):
        row,_=self.push_row()
        row.to_dict.return_value["environment"]="sandbox"
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FCM_ENABLED":"yes"}),patch(
                "mac_commercial_worker.dispatch_commercial_sale_notice") as dispatch:
            result=process_commercial_inbox(self.db,limit=1)
        dispatch.assert_not_called()
        self.assertEqual(result["push_counts"],{"manual_review":1})
        row.reference.update.assert_called_once_with({"commercial_push_pending":False,
                                                      "commercial_push_result":"manual_review"})
