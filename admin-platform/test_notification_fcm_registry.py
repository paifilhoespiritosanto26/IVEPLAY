"""FCM registry checks with an isolated Firestore emulator and a mocked sender."""
import os
import time
import unittest
import uuid
from unittest.mock import Mock, patch

from google.cloud import firestore
import firestore_auth as auth
import notification_fcm as fcm


class NotificationKinds(unittest.TestCase):
    def test_new_kinds_require_their_own_opt_in_category(self):
        with patch.dict(os.environ, IVEPLAY_NOTIFICATION_FCM_SEND="no"):
            for kind, permitted in (("player_registered","customers"),
                                    ("stream_trial_ready","sales"),
                                    ("stream_month_ready","sales"),
                                    ("stream_review","sales")):
                for category in fcm.CATEGORIES:
                    with self.subTest(kind=kind, category=category):
                        if category == permitted:
                            self.assertEqual(fcm.send_notice(None, "founder", category, notice_kind=kind),
                                             {"enabled": False, "sent": 0})
                        else:
                            with self.assertRaises(ValueError):
                                fcm.send_notice(None, "founder", category, notice_kind=kind)

    def test_diagnostic_rejects_invalid_recipient_or_category(self):
        for recipient, category in (("foo/bar","customers"), ("founder","unknown")):
            with self.assertRaises(ValueError):
                fcm.readiness(None, recipient, category)


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "requires isolated Firestore emulator")
class Registry(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-fcm-" + uuid.uuid4().hex[:12])
        self.addCleanup(self.db.close)
        self.enterContext(patch.dict(os.environ, IVEPLAY_NOTIFICATION_FCM_SEND="yes"))
        self.get_app = self.enterContext(patch("firebase_admin.get_app", return_value=Mock(project_id="iveplay")))
        self.send = self.enterContext(patch("firebase_admin.messaging.send"))
        self.owner = "founder"
        self.token = "not-a-real-token-for-offline-tests"
        self.until = int(time.time()) + 600
        self.devices = self.db.collection("private_notification_devices")
        self.actor = auth.ref(self.db, "accounts", self.owner)
        self.actor.set(dict(role="super_admin",status="active",session_epoch=7))
        session = auth.digest("offline-session")
        self.session = auth.ref(self.db, "sessions", session)
        self.session.set(dict(account_id=self.owner,session_epoch=7,expires_at=self.until))
        self.row = dict(token=self.token,session_key=session,session_epoch=7,
                        account_id=self.owner,expires_at=self.until)
        self.doc = self.devices.document(auth.digest(self.token))
        self.prefs = auth.ref(self.db, "notification_preferences", self.owner)
        self.prefs.set(dict(enabled=True,categories={"customers":True,"sales":True}))

    def check(self, candidates, eligible, **reasons):
        self.assertEqual(fcm.readiness(self.db, self.owner, "customers"),
                         dict(candidates=candidates,eligible=eligible,diagnostics=reasons))
        self.get_app.assert_not_called()
        self.send.assert_not_called()

    def test_diagnostic_only_reads_the_intended_account(self):
        self.doc.set(dict(self.row,account_id="other"))
        self.check(0,0,no_registered_devices=1)
        self.doc.set(self.row)
        before = self.doc.get().update_time
        self.check(1,1)
        self.assertEqual(self.doc.get().update_time, before)
        self.prefs.update({"categories.customers":False})
        self.check(1,0,preferences_disabled=1)
        self.assertEqual(fcm.readiness(self.db,self.owner,"sales")["eligible"], 1)
        self.prefs.update({"enabled":False})
        self.check(1,0,preferences_disabled=1)

    def test_device_and_session_guards(self):
        for fields, reason in ((dict(expires_at=1), "device_expired_or_changed"),
                               (dict(token="short"), "invalid_device_token"),
                               (dict(token="different-"+self.token),"token_mismatch"),
                               (dict(session_key="broken"),"invalid_session_reference"),
                               (dict(session_key="f"*64),"session_expired_or_missing"),
                               (dict(session_epoch=6),"session_revoked")):
            self.doc.set(dict(self.row, **fields))
            self.check(1,0,**{reason:1})
        self.doc.set(self.row)
        self.session.update({"expires_at":1})
        self.check(1,0,session_expired_or_missing=1)
        self.session.update({"expires_at":self.until,"session_epoch":6})
        self.check(1,0,session_revoked=1)
        self.session.update({"session_epoch":7})
        self.actor.update({"status":"inactive"})
        self.check(1,0,account_inactive=1)

    def test_expired_tokens_cannot_displace_valid_registration(self):
        batch = self.db.batch()
        for i in range(51):
            batch.set(self.devices.document(f"0000{i:060x}"),dict(self.row,expires_at=1))
        batch.set(self.doc, self.row)
        batch.commit()
        self.check(52,1,device_expired_or_changed=51)
        delivery = fcm.send_notice(self.db,self.owner,"sales",notice_kind="stream_trial_ready")
        self.assertEqual(delivery,dict(enabled=True,sent=1,failed=0,diagnostics={"device_expired_or_changed":51}))
        self.send.assert_called_once()
        msg = self.send.call_args.args[0]
        self.assertEqual(msg.data,{"kind":"iveplay_inbox_v1","notice_kind":"stream_trial_ready"})
        self.assertEqual(msg.webpush.notification.title,"IVEPLAY — Teste de canais liberado")
        self.assertEqual(msg.webpush.notification.body,"A lista de teste foi entregue ao aplicativo.")
        self.session.update({"session_epoch":8})
        self.assertEqual(fcm.send_notice(self.db,self.owner,"customers",notice_kind="player_registered")["sent"],0)
        self.send.assert_called_once()
