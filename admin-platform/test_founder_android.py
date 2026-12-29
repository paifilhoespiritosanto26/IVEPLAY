import os
import time
import unittest
import uuid
from unittest.mock import patch
from flask import Flask
from google.cloud import firestore
import firestore_auth as auth
import founder_android as mobile
import notification_fcm as fcm


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"Firestore emulator only")
class Phone(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ,IVEPLAY_NOTIFICATION_DEVICE_REGISTRY="yes",
                                     IVEPLAY_NOTIFICATION_FCM_SEND="no"))
        self.db=db=firestore.Client(project="demo-phone-"+uuid.uuid4().hex[:12])
        self.addCleanup(db.close)
        app=Flask("android")
        app.register_error_handler(auth.AuthError,lambda e:("denied",403))
        mobile.register(app,db)
        self.http=app.test_client()
        self.url="/api/founder/android"
        self.bearer="b"*43
        self.secret="a"*64
        self.owner=db.document("system/super_admin")
        self.owner.set(dict(account_id="founder"))
        self.actor=db.document("accounts/founder")
        self.actor.set(dict(status="active",role="super_admin",session_epoch=3))
        self.session=db.document("sessions/"+auth.digest(self.bearer))
        self.session.set(dict(account_id="founder",session_epoch=3,expires_at=int(time.time())+3600))
        self.pref=db.document("notification_preferences/founder")
        self.pref.set(dict(enabled=True,categories=dict(pix=True,sales=True,activations=True,customers=True)))

    def control(self,action="authorize_90_days",secret=None):
        return self.http.post(self.url,json=dict(action=action,device=auth.digest(secret or self.secret)),
            headers={"Authorization":"Bearer "+self.bearer})

    def feed(self,key=None):
        return self.http.get(self.url+"/events",headers={"Authorization":"Device "+(key or self.secret)})

    def test_only_founder_can_pair_and_grant_cannot_access_panel(self):
        self.assertEqual(self.http.post(self.url,json={}).status_code,403)
        self.assertEqual(self.feed().status_code,403)
        self.assertFalse(self.control("refresh").json["connected"])
        self.assertEqual(self.control("unknown").status_code,400)
        self.assertEqual(self.control().status_code,200)
        self.assertEqual(self.feed("c"*64).status_code,403)
        self.assertEqual(self.http.post(self.url,headers={"Authorization":"Device "+self.secret}).status_code,403)
        self.assertEqual(self.feed().json["events"],[])
        self.assertTrue(self.feed().cache_control.no_store)
        self.assertNotIn(self.secret,str(mobile.link(self.db).get().to_dict()))
        self.owner.set(dict(account_id="other"))
        self.assertEqual(self.control().status_code,403)
        self.assertEqual(self.feed().status_code,403)

    def test_one_grant_and_no_history_or_leaks(self):
        self.control()
        mobile.publish(self.db,"other","sales")
        mobile.publish(self.db,"founder","unknown")
        mobile.publish(self.db,"founder","test")
        self.assertEqual(self.feed().json["events"],[])
        for kind in ("license_pix","license_paid","stream_request","stream_trial_ready",
                     "stream_month_ready","player_registered","activations"):
            mobile.publish(self.db,"founder",kind)
        alerts=self.feed().json["events"]
        self.assertEqual(len(alerts),7)
        self.assertTrue(all(set(a)=={"kind","id"} for a in alerts))
        self.assertTrue(self.control("refresh","d"*64).json["other"])
        self.assertEqual(self.control(secret="d"*64).status_code,200)
        self.assertEqual(self.feed().status_code,403)
        self.assertEqual(self.feed("d"*64).json["events"],[])
        self.control("disconnect","d"*64)
        self.assertEqual(self.feed("d"*64).status_code,403)

    def test_paid_stream_uses_known_phone_title_and_sales_preferences(self):
        from founder_details import snapshot
        self.control()
        info = snapshot(dict(app="pro",mac="02:AA:BB:CC:12:34",paid=True,
                             kind="calendar",cents=2500),int(time.time()))
        fcm.send_notice(self.db,"founder","sales",notice_kind="stream_paid",details=info)
        def feed():
            return self.http.get(self.url+"/events",headers={"Authorization":"Device "+self.secret,
                "X-Ive-Alert-Details":"1"}).json["events"]
        event, = feed()
        self.assertEqual(event["kind"],"pix")
        self.assertIn("Pro · MAC final 12:34",event["detail"])
        self.assertIn("Pix de streaming confirmado R$ 25,00. Lista mensal em preparação. Vencimento a definir.",event["detail"])
        self.assertNotIn("Licença",event["detail"])
        self.pref.update(dict(categories=dict(pix=True,sales=False)))
        self.assertEqual(feed(),[])

    def test_scoped_details_for_paired_phone(self):
        from founder_details import snapshot
        self.control()
        now = int(time.time())
        mac = "02:AB:CD:EF:12:34"
        info = snapshot(dict(app="pro",mac=mac),now,now+86400,500)
        info.update(token="private", mac=mac, name="secret")
        for owner in ("other", "founder"):
            fcm.send_notice(self.db,owner,"sales",notice_kind="license_pix",details=info)
        legacy, = self.feed().json["events"]
        self.assertEqual(set(legacy), {"kind","id"})
        event, = self.http.get(self.url+"/events", headers={
            "Authorization":"Device "+self.secret, "X-Ive-Alert-Details":"1"}).json["events"]
        self.assertEqual(event["id"],legacy["id"])
        self.assertIn("Pro · MAC final 12:34",event["detail"])
        self.assertIn("R$ 5,00",event["detail"])
        for value in (mac, "private", "secret"):
            self.assertNotIn(value,str(event))
            self.assertNotIn(value,str(mobile.link(self.db).get().to_dict()))
        self.pref.update(dict(categories=dict(customers=True)))
        self.assertEqual(self.feed().json["events"],[])

    def test_control_expiry_and_revocation(self):
        now=int(time.time())
        end=self.control().json["expires_at"]
        self.assertTrue(90*86400<=end-now<=90*86400+5)
        self.session.update(dict(expires_at=1))
        self.assertEqual(self.feed().status_code,200)
        self.assertEqual(self.control("refresh").status_code,403)
        with patch("time.time",return_value=end):
            self.assertEqual(self.feed().status_code,403)
        self.actor.update(dict(session_epoch=4))
        self.assertEqual(self.feed().status_code,403)
        self.actor.update(dict(session_epoch=3))
        self.pref.update(dict(push_epoch=1))
        self.assertEqual(self.feed().status_code,403)
        self.pref.update(dict(push_epoch=0))
        self.assertEqual(self.feed().status_code,200)
        auth.logout(self.db,self.bearer)
        self.assertEqual(self.feed().status_code,403)

    def test_real_round_trip_without_web_push_or_sale(self):
        self.control()
        item=self.control("verify").json["check"]
        self.assertEqual(self.feed().json["events"],[dict(kind="test",id=item)])
        self.assertEqual(self.control("verify").status_code,429)
        self.assertEqual(self.control("refresh").status_code,200)
        self.assertEqual(self.feed().json["events"][0]["id"],item)
        self.assertFalse(list(self.db.collection("activation_sales").stream()))

    def test_one_event_for_verified_pix_and_disabled_preferences(self):
        self.control()
        self.pref.update(dict(categories=dict(pix=True)))
        for kind in ("license_paid","license_pix","stream_request"):
            fcm.send_notice(self.db,"founder","sales",notice_kind=kind)
        self.assertEqual([i["kind"] for i in self.feed().json["events"]],["license_pix"])
        self.pref.update(dict(categories=dict(messages=True)))
        self.assertEqual(self.feed().json["events"],[])
        self.pref.update(dict(enabled=False))
        self.assertEqual(self.feed().status_code,403)

    def test_native_sync_is_scoped_and_revocable(self):
        token="fake_phone_token_"+"a"*80
        def bind(secret, value):
            return self.http.post(self.url,json={"fcm":value},headers={"Authorization":"Device "+secret})
        self.assertEqual(bind(self.secret,token).status_code,403)
        self.control()
        self.assertEqual(bind("c"*64,token).status_code,403)
        self.assertEqual(bind(self.secret,"invalid").status_code,400)
        self.assertEqual(bind(self.secret,token).status_code,200)
        self.control("refresh")
        with patch.dict(os.environ,IVEPLAY_NOTIFICATION_FCM_SEND="yes"), patch.object(fcm,"notification_app",return_value=object()), patch.object(fcm,"_deliver_registered_notice"), patch("firebase_admin.messaging.send") as send:
            fcm.send_notice(self.db,"founder","sales",notice_kind="stream_paid")
            send.assert_called_once()
            msg=send.call_args.args[0]
            self.assertEqual(msg.token,token)
            self.assertEqual(msg.data,{"kind":"founder_sync_v1"})
            self.assertIsNone(msg.notification)
            self.assertEqual(msg.android.restricted_package_name,"com.iveplay.fundador.alertas")
            self.assertNotIn(token,str(self.feed().json))
            self.assertEqual(self.feed().json["events"],self.feed().json["events"])
            send.side_effect=TimeoutError()
            self.assertEqual(self.control("verify").status_code,200)
            self.assertEqual(len(self.feed().json["events"]),2)
            self.control("disconnect")
            self.assertEqual(bind(self.secret,token).status_code,403)
            fcm.send_notice(self.db,"founder","sales",notice_kind="stream_paid")
            self.assertEqual(send.call_count,2)

    def test_locked_screen_timer(self):
        self.control()
        self.assertEqual(self.control("verify_5s").status_code,409)
        token="fake_phone_token_"+"a"*80
        mobile.link(self.db).update({"fcm":token})
        with patch.dict(os.environ,IVEPLAY_NOTIFICATION_FCM_SEND="yes"), patch.object(mobile.threading,"Timer") as timer, patch.object(fcm,"wake_phone") as send:
            self.assertEqual(self.control("verify_5s",secret="f"*64).status_code,409)
            result=self.control("verify_5s")
            self.assertEqual(result.status_code,202)
            self.assertEqual(result.json,dict(scheduled=True,delay=5))
            timer.return_value.start.assert_called_once()
            self.assertEqual(timer.call_args.args,(5,mobile.delayed_check))
            args=timer.call_args.kwargs["args"]
            self.assertEqual(self.control("verify").status_code,429)
            self.assertEqual(self.control("verify_5s").status_code,429)
            self.control("refresh")
            self.assertEqual(self.feed().json["events"],[])
            send.assert_not_called()
            mobile.delayed_check(*args)
            mobile.delayed_check(*args)
            send.assert_called_once_with(token)
            self.assertEqual([e["kind"] for e in self.feed().json["events"]],["test"])
            self.assertFalse(list(self.db.collection("activation_sales").stream()))

    def test_timer_revoked_before_release(self):
        self.control()
        mobile.link(self.db).update({"fcm":"x"*80})
        with patch.dict(os.environ,IVEPLAY_NOTIFICATION_FCM_SEND="yes"), patch.object(mobile.threading,"Timer") as timer, patch.object(fcm,"wake_phone") as send:
            self.assertEqual(self.control("verify_5s").status_code,202)
            self.control("disconnect")
            mobile.delayed_check(*timer.call_args.kwargs["args"])
            send.assert_not_called()
