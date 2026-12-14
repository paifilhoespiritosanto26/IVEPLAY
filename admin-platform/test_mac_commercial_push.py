import os
import unittest
from unittest.mock import Mock, patch
from mac_commercial_push import dispatch_commercial_sale_notice


class CommercialPushTests(unittest.TestCase):
    def setUp(self):
        self.db=Mock(project="iveplay")
        self.tx=self.db.transaction.return_value
        self.fid="a"*64
        self.notice=Mock()
        self.row={"environment":"production","category":"sales",
                  "notice_kind":"sales","fulfillment_id":self.fid}
        self.notice.get.return_value.to_dict.return_value=self.row
        self.docs={}
        for col,key,data in (
            ("system","commercial_guard",dict(purpose="iveplay-commercial",project="iveplay",database="commercial",synthetic_data_only=False)),
            ("system","homologation_guard",None),
            ("activation_sales",self.fid,dict(event_id=self.fid,seller_id="seller")),
        ):
            doc=Mock()
            doc.get.return_value.to_dict.return_value=data
            doc.get.return_value.exists=data is not None
            self.docs[col,key]=doc
        parent=Mock()
        parent.collection.return_value.document.return_value=self.notice
        self.docs["notification_inboxes","seller"]=parent
        def ref(client,col,key):
            return self.docs[col,key]
        def update(doc,fields):
            if doc is self.notice:
                self.row.update(fields)
        self.tx.update.side_effect=update
        self.send=Mock(return_value={"sent":1})
        self.app=Mock(project_id="iveplay")
        for p in (
            patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FCM_ENABLED":"yes"}),
            patch("mac_commercial_push.verify_commercial_configuration",return_value=("iveplay","commercial")),
            patch("mac_commercial_push.ref",ref),
            patch("mac_commercial_push.firestore.transactional",lambda fn:fn),
            patch("mac_commercial_push.account_chain",return_value={"seller":{"role":"master_revenda"}}),
            patch("mac_commercial_push._commercial_fcm",return_value=self.app),
            patch("mac_commercial_push._deliver_registered_notice",self.send),
        ):
            p.start()
            self.addCleanup(p.stop)

    def dispatch(self):
        return dispatch_commercial_sale_notice(self.db,"seller",self.fid)

    def test_single_attempt_and_duplicate(self):
        self.assertEqual(self.dispatch(),{"status":"accepted","sent":1})
        self.assertEqual(self.dispatch(),{"status":"unchanged"})
        self.send.assert_called_once_with(self.db,"seller","sales","sales",self.app)
        self.notice.update.assert_called_once_with({"commercial_push_status":"accepted","commercial_push_sent":1})

    def test_ambiguous_delivery_never_repeats(self):
        self.send.side_effect=RuntimeError("ambiguous")
        self.assertEqual(self.dispatch(),{"status":"uncertain","sent":0})
        self.assertEqual(self.dispatch(),{"status":"unchanged"})
        self.send.assert_called_once()

    def test_disabled_or_wrong_sale_never_sends(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FCM_ENABLED":"no"}):
            self.assertEqual(self.dispatch(),{"status":"disabled"})
        self.docs["activation_sales",self.fid].get.return_value.to_dict.return_value["seller_id"]="other"
        self.assertEqual(self.dispatch(),{"status":"manual_review"})
        self.send.assert_not_called()
        self.tx.update.assert_not_called()

    def test_changed_guard_never_sends(self):
        self.docs["system","homologation_guard"].get.return_value.exists=True
        with self.assertRaises(RuntimeError):
            self.dispatch()
        self.send.assert_not_called()
        self.tx.update.assert_not_called()
