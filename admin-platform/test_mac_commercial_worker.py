import os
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
            patch.dict(os.environ,{k:"yes" for k in (
                "IVEPLAY_COMMERCIAL_WORKER_ENABLED",
                "IVEPLAY_COMMERCIAL_WORKER_READY",
                "IVEPLAY_COMMERCIAL_MAC_ENABLED",
                "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
                "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED")}),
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

    def test_worker_not_ready_never_reads_or_processes(self):
        with patch.dict(os.environ, {"IVEPLAY_COMMERCIAL_WORKER_READY": "no"}):
            self.assertEqual(process_commercial_inbox(self.db), {"status": "disabled"})
        self.db.collection.assert_not_called()
        self.reconcile.assert_not_called()
        self.fulfill.assert_not_called()

    def test_commercial_mac_disabled_never_reads(self):
        with patch.dict(os.environ, {"IVEPLAY_COMMERCIAL_MAC_ENABLED": "no"}):
            self.assertEqual(process_commercial_inbox(self.db), {"status": "disabled"})
        self.db.collection.assert_not_called()

    def test_disabled_stage_flags_never_read_inbox(self):
        for flag in ("IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
                     "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED"):
            with self.subTest(flag=flag), patch.dict(os.environ,{flag:"no"}):
                self.assertEqual(process_commercial_inbox(self.db),{"status":"disabled"})
        self.db.collection.assert_not_called()
        self.reconcile.assert_not_called()
        self.fulfill.assert_not_called()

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

    def test_invalid_worker_limits_do_not_query_database(self):
        for limit in (0, -1, 26, True, 1.5, "10", None):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                process_commercial_inbox(self.db, limit=limit)
        self.db.collection.assert_not_called()

    def test_invalid_cursor_keys_and_values_do_not_query_database(self):
        for cursors in ({"unknown": None}, {"verified": "A"*64},
                        {"verified": "../unsafe"}, {"verified": 123},
                        [], {"pending_verification": "f"*63}):
            with self.subTest(cursors=cursors), self.assertRaises(ValueError):
                process_commercial_inbox(self.db, cursors=cursors)
        self.db.collection.assert_not_called()

    def test_unexpected_stage_result_is_counted_without_granting_access(self):
        self.reconcile.return_value={"status":"unexpected_provider_state"}
        result=process_commercial_inbox(self.db,limit=1)
        self.assertEqual(result["counts"],{"unexpected":1,"fulfilled":1})
        self.fulfill.assert_called_once_with(self.db,self.verified.id)

    def test_failed_fulfillment_is_counted_for_retry(self):
        self.reconcile.return_value={"status":"verified"}
        self.fulfill.side_effect=RuntimeError("temporary")
        result=process_commercial_inbox(self.db,limit=1)
        self.assertEqual(result["counts"],{"retry":2})
        self.assertEqual(self.fulfill.call_count,2)

    def test_cursor_bounds(self):
        with self.assertRaises(ValueError):
            process_commercial_inbox(self.db,limit=26)
        with self.assertRaises(ValueError):
            process_commercial_inbox(self.db,{"verified":"bad/path"})
        self.db.collection.assert_not_called()
