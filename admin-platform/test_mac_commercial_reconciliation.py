import hashlib
import os
import unittest
from unittest.mock import Mock, patch
from mac_commercial_reconciliation import reconcile_commercial_mac_event


class CommercialReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock(project="iveplay")
        self.tx = self.db.transaction.return_value
        self.key = hashlib.sha256(b"mac-production-event:evt_1").hexdigest()
        self.pid, self.oid = "pay_test", "a"*64
        self.event = {"environment":"production","event":"PAYMENT_RECEIVED",
                      "event_id":"evt_1","payment_id":self.pid,
                      "status":"pending_verification"}
        self.order = {"environment":"production","order_id":self.oid,
                      "payment_id":self.pid,"status":"payment_bound"}
        self.receipt = {"environment":"production","order_id":self.oid,
                        "payment_id":self.pid,"verified":True}
        self.docs = {}
        for col, ident, row in (
            ("commercial_mac_inbox",self.key,self.event),
            ("commercial_mac_payment_index",self.pid,{"order_id":self.oid}),
            ("commercial_mac_orders",self.oid,self.order),
            ("commercial_mac_verified_evidence",self.pid,None),
            ("system","commercial_guard",{"purpose":"iveplay-commercial","project":"iveplay",
                        "database":"commercial","synthetic_data_only":False}),
            ("system","homologation_guard",None),
        ):
            doc = Mock()
            doc.get.return_value.to_dict.return_value = row
            doc.get.return_value.exists = row is not None
            self.docs[col,ident] = doc
        def collection(col):
            c = Mock()
            c.document.side_effect = lambda ident:self.docs[col,ident]
            return c
        self.db.collection.side_effect = collection
        for p in (patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED":"yes"}),
                  patch("mac_commercial_reconciliation.verify_commercial_configuration",
                        return_value=("iveplay","commercial")),
                  patch("mac_commercial_reconciliation.firestore.transactional",lambda fn:fn),
                  patch("mac_commercial_reconciliation.retrieve_commercial_mac_payment",
                        return_value={"id":self.pid}),
                  patch("mac_commercial_reconciliation.validate_mac_provider_payment",
                        return_value=({},self.receipt))):
            m = p.start()
            self.addCleanup(p.stop)
            if hasattr(m,"assert_called_once_with") and getattr(m,"_mock_name",None) == "retrieve_commercial_mac_payment":
                self.retrieve = m

    def test_verified_evidence_only(self):
        self.assertEqual(reconcile_commercial_mac_event(self.db,self.key),{"status":"verified"})
        self.tx.create.assert_called_once()
        self.assertEqual(self.tx.create.call_args.args[0],
                         self.docs["commercial_mac_verified_evidence",self.pid])
        self.tx.update.assert_called_once_with(self.docs["commercial_mac_inbox",self.key],
                                               {"status":"verified","order_id":self.oid})

    def test_disabled_and_unmatched_do_not_write(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED":"no"}):
            self.assertEqual(reconcile_commercial_mac_event(self.db,self.key),{"status":"disabled"})
        self.order["environment"]="sandbox"
        self.assertEqual(reconcile_commercial_mac_event(self.db,self.key),{"status":"unmatched"})
        self.tx.create.assert_not_called()
        self.tx.update.assert_not_called()

    def test_conflicting_evidence_not_overwritten(self):
        self.docs["commercial_mac_verified_evidence",self.pid].get.return_value.to_dict.return_value = {
            **self.receipt,"verified":False,"verified_at":1}
        self.assertEqual(reconcile_commercial_mac_event(self.db,self.key),{"status":"manual_review"})
        self.tx.create.assert_not_called()
        self.tx.update.assert_not_called()

    def test_late_duplicate_event_reuses_existing_evidence(self):
        self.order["status"]="fulfilled"
        self.docs["commercial_mac_verified_evidence",self.pid].get.return_value.to_dict.return_value = {
            **self.receipt,"verified_at":1}
        self.assertEqual(reconcile_commercial_mac_event(self.db,self.key),{"status":"verified"})
        self.tx.create.assert_not_called()
        self.tx.update.assert_called_once_with(self.docs["commercial_mac_inbox",self.key],
                                               {"status":"verified","order_id":self.oid})

    def test_fulfilled_order_without_evidence_requires_review(self):
        self.order["status"]="fulfilled"
        self.assertEqual(reconcile_commercial_mac_event(self.db,self.key),{"status":"manual_review"})
        self.tx.create.assert_not_called()
        self.tx.update.assert_not_called()

    def test_guard_change_prevents_commit(self):
        self.docs["system","homologation_guard"].get.return_value.exists = True
        with self.assertRaises(RuntimeError):
            reconcile_commercial_mac_event(self.db,self.key)
        self.tx.create.assert_not_called()
        self.tx.update.assert_not_called()
