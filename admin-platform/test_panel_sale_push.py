import os
import sys
import unittest
from unittest.mock import MagicMock, patch
import panel_sale_push as bridge


class PanelPushTest(unittest.TestCase):
    def setUp(self):
        flags = {k: "yes" for k in ("IVEPLAY_FOUNDER_SALE_INBOX", "IVEPLAY_NOTIFICATION_FCM_SEND",
                                    "IVEPLAY_NOTIFICATION_DEVICE_REGISTRY")}
        env = patch.dict(os.environ, flags, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.mods = {name: MagicMock() for name in ("commercial_resellers","founder_sale_inbox",
                     "firestore_auth","notification_fcm","google.cloud","google",
                     "mac_commercial_preflight")}
        self.mods["google.cloud"].firestore.transactional = lambda f: f
        modules = patch.dict(sys.modules, self.mods)
        modules.start()
        self.addCleanup(modules.stop)
        sys.modules.pop("mac_commercial_push",None)
        import mac_commercial_push as push
        self.push = push
        self.mods["mac_commercial_preflight"].verify_commercial_configuration.return_value=("iveplay-fbbac","(default)")
        self.db=MagicMock()
        self.fi="a"*64
        self.panel=MagicMock()
        res=self.mods["commercial_resellers"]
        res.roots.return_value=("panel","founder")
        res.private_client.return_value=self.panel
        self.mods["firestore_auth"].account_chain.return_value={"panel":{}, "child":{}}
        self.inbox=self.mods["founder_sale_inbox"]
        self.inbox.verified_labels.return_value=[(self.fi,"ULTRA HD")]
        self.inbox.panel_binding.return_value="founder"
        self.send=self.mods["notification_fcm"].send_notice
        self.send.return_value={"sent":1}

    def deliver(self,seller="founder"):
        return bridge.deliver_panel_sale(self.db,seller,self.fi)

    def test_founder(self):
        self.assertEqual(self.deliver()["sent"],1)
        self.send.assert_called_once_with(self.panel,"panel","sales",notice_kind="license_pix")

    def test_reseller(self):
        self.db.collection().document().get().to_dict.return_value={"panel_id":"child"}
        self.inbox.panel_binding.return_value="reseller"
        self.deliver("reseller")
        self.send.assert_called_once_with(self.panel,"child","sales",notice_kind="license_pix")

    def test_wrong_owner(self):
        self.inbox.panel_binding.return_value="another"
        self.assertEqual(self.deliver()["status"],"manual_review")
        self.send.assert_not_called()

    def test_unverified(self):
        self.inbox.verified_labels.return_value=[]
        self.deliver()
        self.send.assert_not_called()

    def test_disabled(self):
        for key in list(os.environ):
            with patch.dict(os.environ,{key:"no"}):
                self.assertFalse(bridge.panel_push_enabled())
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_FCM_ENABLED":"yes"}):
            self.assertFalse(bridge.panel_push_enabled())

    def dispatch(self,**extras):
        notice=dict(environment="production",category="sales",notice_kind="sales",
                    fulfillment_id=self.fi,created_at=int(self.push.time.time()))
        notice.update(extras)
        ref=self.mods["firestore_auth"].ref
        ref.return_value.get.return_value.to_dict.side_effect=[
            dict(purpose="iveplay-commercial",project="iveplay-fbbac",database="(default)",synthetic_data_only=False),
            dict(event_id=self.fi,seller_id="founder")]
        ref.return_value.get.return_value.exists=False
        ref.return_value.collection().document().get().to_dict.return_value=notice
        return self.push.dispatch_commercial_sale_notice(self.db,"founder",self.fi)["status"]

    def test_stale(self):
        self.assertEqual(self.dispatch(created_at=1),"expired")
        self.send.assert_not_called()

    def test_duplicate(self):
        self.assertEqual(self.dispatch(commercial_push_attempted_at=1),"unchanged")
        self.send.assert_not_called()

    def test_no_device(self):
        self.send.return_value={"sent":0}
        self.assertEqual(self.dispatch(),"not_delivered")

    def test_fresh(self):
        self.assertEqual(self.dispatch(),"accepted")
        self.send.assert_called_once()
