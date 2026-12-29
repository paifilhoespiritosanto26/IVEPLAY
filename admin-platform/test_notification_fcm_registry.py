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
                                    ("stream_paid","sales"),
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

    def test_single_pix_activation_alert_respects_matching_topics(self):
        self.doc.set(self.row)
        for topics,count in ((["pix"],1),(["activations"],1),(["sales"],1),
                             (["pix","sales","activations"],1),(["messages"],0),([],0)):
            with self.subTest(topics=topics):
                self.prefs.set(dict(enabled=True,categories={k:True for k in topics}))
                self.send.reset_mock()
                out=fcm.send_notice(self.db,self.owner,"sales",notice_kind="license_pix")
                self.assertEqual(out["sent"],count)
                self.assertEqual(self.send.call_count,count)
        self.prefs.set(dict(enabled=True,categories={"pix":True}))
        self.assertEqual(fcm.send_notice(self.db,self.owner,"sales",notice_kind="license_paid")["sent"],0)
        self.prefs.set(dict(enabled=False,categories={"pix":True}))
        self.assertEqual(fcm.send_notice(self.db,self.owner,"sales",notice_kind="license_pix")["sent"],0)

    def test_status_hides_tokens_and_rejects_expired_sessions(self):
        self.doc.set(self.row)
        status=fcm.phone_status(self.db,self.owner,self.row["session_key"])
        self.assertEqual(status["devices"],1)
        self.assertEqual(status["current_until"],self.until)
        self.assertNotIn(self.token,str(status))
        self.assertNotIn(self.row["session_key"],str(status))
        self.assertEqual(fcm.phone_status(self.db,self.owner,"other")["current_until"],0)
        self.session.delete()
        self.assertEqual(fcm.phone_status(self.db,self.owner)["devices"],0)
        self.doc.update({"expires_at":0})
        self.assertIn("device_expired_or_changed",fcm.phone_status(self.db,self.owner)["reasons"])
        self.send.assert_not_called()

    def test_founder_verification_owner_only_and_rate_limited(self):
        import firestore_panel_homologation as panel
        self.doc.set(self.row)
        self.db.document("system/super_admin").set(dict(account_id=self.owner))
        token="x"*43
        self.db.document("sessions/"+auth.digest(token)).set(dict(account_id=self.owner,session_epoch=7,expires_at=self.until))
        headers={"Authorization":"Bearer "+token}
        with patch.dict("os.environ",{"IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes","IVEPLAY_NOTIFICATION_FCM_SEND":"yes"},clear=True), \
             patch.object(panel,"verify_private_database"):
            http=panel.create_panel_homologation_app(self.db).test_client()
            route="/api/founder/notifications/"
            self.assertEqual(http.get(route+"status").status_code,403)
            self.assertEqual(http.get(route+"status",headers=headers).json["devices"],1)
            self.assertEqual(http.post(route+"verify",headers=headers,json={}).status_code,400)
            send=lambda:http.post(route+"verify",headers=headers,json={"confirm":"VERIFY_PHONE"})
            self.assertEqual(send().json["sent"],1)
            self.assertEqual(send().status_code,429)
            self.db.document("system/super_admin").set(dict(account_id="new-owner"))
            self.assertEqual(send().status_code,403)
            self.assertEqual(http.get(route+"status",headers=headers).status_code,403)
            self.send.assert_called_once()

    def phone_controls(self):
        from flask import Flask
        import notification_devices
        app = Flask("alerts")
        app.register_error_handler(auth.AuthError, lambda err: ("denied",403))
        notification_devices.register_device_routes(app,self.db)
        owner = self.db.document("system/super_admin")
        owner.set(dict(account_id=self.owner))
        bearer="t"*43
        session = self.db.document("sessions/"+auth.digest(bearer))
        session.set(dict(account_id=self.owner,session_epoch=7,expires_at=self.until))
        def put(**kw):
            return app.test_client().put("/api/notifications/device",
                headers={"Authorization":"Bearer "+bearer},json=dict(token=self.token,**kw))
        return put, owner, session, bearer

    def test_personal_phone_can_outlast_login_but_cannot_extend_admin_access(self):
        put,owner,session,bearer=self.phone_controls()
        self.assertEqual(put(push_days=900).status_code,400)
        self.assertEqual(put(push_days=True).status_code,400)
        with patch("time.time",return_value=self.until-600):
            r=put(push_days=90)
        self.assertEqual(r.status_code,200)
        self.assertTrue(r.json["push_only"])
        self.assertEqual(r.json["expires_at"],self.until-600+90*86400)
        self.assertEqual(session.get().to_dict()["expires_at"],self.until)
        self.assertTrue(put().json["push_only"])
        session.update({"expires_at":1})
        self.check(1,1)
        with self.assertRaises(auth.AuthError):
            auth.session_actor(self.db,None,bearer,self.until+1)
        self.assertEqual(fcm.send_notice(self.db,self.owner,"sales",notice_kind="license_pix")["sent"],1)
        self.send.assert_called_once()
        self.get_app.reset_mock()
        self.send.reset_mock()
        owner.set(dict(account_id="other"))
        self.check(1,0,session_revoked=1)
        owner.set(dict(account_id=self.owner))
        self.actor.update({"session_epoch":8})
        self.check(1,0,session_revoked=1)
        self.actor.update({"session_epoch":7})
        auth.logout(self.db,bearer)
        self.check(1,0,session_expired_or_missing=1)

    def test_phone_holder_consent_revocation_and_deadline(self):
        put,owner,session,bearer=self.phone_controls()
        self.assertFalse(put().json["push_only"])
        self.assertEqual(put().json["expires_at"],self.until)
        owner.set(dict(account_id="other"))
        r=put(push_days=90)
        self.assertEqual(r.status_code,403)
        self.assertFalse(self.doc.get().to_dict().get("push_only"))
        owner.set(dict(account_id=self.owner))
        end=put(push_days=90).json["expires_at"]
        with patch("time.time",return_value=end):
            self.check(1,0,device_expired_or_changed=1)
        self.prefs.update({"push_epoch":1})
        self.check(1,0,session_revoked=1)
        self.assertFalse(put().json["push_only"])
        self.assertTrue(put(push_days=90).json["push_only"])
        session.update({"phone_key":"another"})
        self.check(1,0,session_revoked=1)
