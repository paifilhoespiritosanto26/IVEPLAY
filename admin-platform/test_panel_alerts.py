import os,time,uuid,unittest
from unittest.mock import patch,Mock
from google.cloud import firestore
import firestore_auth as auth
import firestore_panel_homologation as panel
import founder_android as mobile
import notification_fcm as fcm
import player_notices
from founder_details import snapshot


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"emulator only")
class PanelAlerts(unittest.TestCase):
    def setUp(self):
        self.db=db=firestore.Client(project="demo-notice-"+uuid.uuid4().hex[:10])
        self.addCleanup(db.close)
        self.enterContext(patch.dict(os.environ,IVEPLAY_NOTIFICATION_FCM_SEND="no",
            IVEPLAY_NOTIFICATION_DEVICE_REGISTRY="yes",IVEPLAY_PRIVATE_PANEL_PREVIEW="yes"))
        # The factory rejects emulator environments. Pass only the already-bound
        # demo client and mock the production preflight during route assembly.
        self.assertTrue(db.project.startswith("demo-"))
        with patch.object(panel,"verify_private_database"), patch.dict(os.environ, FIRESTORE_EMULATOR_HOST=""):
            self.http=panel.create_panel_homologation_app(db).test_client()
        self.now=int(time.time())
        db.document("system/super_admin").set({"account_id":"root"})
        self.people=["root","chef","ultra","master","other"]
        for i,(name,role,parent) in enumerate(zip(self.people,
                ["super_admin","chef_master","ultra_master","master_revenda","master_revenda"],
                [None,"root","chef","ultra","ultra"])):
            db.document("accounts/"+name).set(dict(role=role,status="active",parent_id=parent))
            db.document("notification_preferences/"+name).set(dict(enabled=True,categories={
                "sales":True,"pix":True,"customers":True,"renewals":True,"messages":True}))
            self.session(name).set(dict(account_id=name,expires_at=self.now+3600))

    def token(self,name):
        return auth.digest(name)[:43]

    def session(self,name):
        return self.db.document("sessions/"+auth.digest(self.token(name)))

    def headers(self,name):
        return {"Authorization":"Bearer "+self.token(name)}

    def control(self,name,action="authorize_90_days",device=None):
        url="/api/founder/android" if name=="root" else "/api/notifications/android"
        return self.http.post(url,headers=self.headers(name),json=dict(action=action,
            device=auth.digest(auth.digest("device-"+(device or name)))))

    def fetch(self,name):
        return self.http.get("/api/founder/android/events",headers={
            "Authorization":"Device "+auth.digest("device-"+name),"X-Ive-Alert-Details":"1"})

    def test_separate_grants_and_details(self):
        for name in self.people:
            self.assertEqual(self.control(name).status_code,200)
        for name in self.people:
            data=snapshot(dict(app="pro",mac="02:AA:BB:CC:34:56"),self.now,self.now+86400,500)
            fcm.send_notice(self.db,name,"sales",notice_kind="license_pix",details=data)
            feed=self.fetch(name).json
            self.assertEqual(len(feed["events"]),1)
            self.assertIn("34:56",str(feed))
            self.assertNotIn("02:AA",str(feed))
            if name!="root":self.assertNotIn("health",feed)
            self.assertEqual(self.control(name,"disconnect").status_code,200)
            self.assertEqual(self.fetch(name).status_code,403)

    def test_collision_rotation_parent_and_logout(self):
        self.assertEqual(self.control("master").status_code,200)
        self.assertEqual(self.control("other",device="master").status_code,409)
        self.assertEqual(self.control("root",device="master").status_code,409)
        self.assertEqual(self.control("master",device="replacement").status_code,200)
        self.assertEqual(self.fetch("master").status_code,403)
        self.session("master").update({"expires_at":self.now-1})
        self.assertEqual(self.fetch("replacement").status_code,200)
        self.assertEqual(self.control("master","refresh").status_code,403)
        self.db.document("accounts/chef").update({"status":"blocked"})
        self.assertEqual(self.fetch("replacement").status_code,403)
        self.db.document("accounts/chef").update({"status":"active"})
        self.session("master").delete()
        self.assertEqual(self.fetch("replacement").status_code,403)

    def test_private_timer_and_denied_founder_routes(self):
        self.assertEqual(self.control("master").status_code,200)
        self.assertEqual(self.control("other").status_code,200)
        self.assertEqual(self.http.post("/api/founder/android",headers=self.headers("master"),
            json=dict(device="f"*64,action="authorize_90_days")).status_code,403)
        result=self.http.post("/api/founder/android",headers={"Authorization":"Device "+auth.digest("device-master")},
            json={"fcm":"m"*45})
        self.assertEqual(result.status_code,200)
        with patch.dict(os.environ,IVEPLAY_NOTIFICATION_FCM_SEND="yes"),patch("threading.Timer") as timer,patch("notification_fcm.wake_phone") as wake:
            self.assertEqual(self.control("master","verify_5s").status_code,202)
            mobile.delayed_check(*timer.call_args.kwargs["args"])
            wake.assert_called_once_with("m"*45)
            self.assertEqual(len(self.fetch("master").json["events"]),1)
            self.assertEqual(self.fetch("other").json["events"],[])
            self.assertEqual(self.control("master","verify").status_code,429)

    def test_browser_consent_and_scoped_confirmation(self):
        for name in self.people[1:]:
            h=self.headers(name)
            result=self.http.put("/api/notifications/device",headers=h,json={"token":name*24,"push_days":90})
            self.assertTrue(result.json["push_only"])
            self.assertEqual(self.http.get("/api/notifications/status",headers=h).json["devices"],1)
            self.assertEqual(self.http.get("/api/founder/notifications/status",headers=h).status_code,403)
            with patch.object(fcm,"send_notice",return_value={"sent":1}) as send:
                def verify():
                    return self.http.post("/api/notifications/verify",headers=h,json={"confirm":"VERIFY_PHONE"})
                self.assertEqual(verify().status_code,200)
                self.assertEqual(verify().status_code,429)
                self.assertEqual(send.call_args.args[1],name)
            self.session(name).update({"expires_at":self.now-1})
            self.assertEqual(fcm.readiness(self.db,name,"sales")["eligible"],1)
            self.db.document("notification_preferences/"+name).update({"push_epoch":1})
            self.assertEqual(fcm.readiness(self.db,name,"sales")["eligible"],0)

    def test_trial_is_only_for_bound_seller(self):
        import firestore_devices
        code="IVE-"+"A"*16
        self.db.document("seller_referrals/master").set({"code":code})
        self.db.document("referral_codes/"+code).set({"seller_id":"master"})
        dev=firestore_devices.register(self.db,"pro","e"*64,referral_code=code)
        firestore_devices.trial(self.db,dev["id"],"e"*64)
        with patch.object(fcm,"send_notice",return_value={"sent":1}) as send:
            player_notices.drain(self.db)
            player_notices.drain(self.db)
            self.assertEqual(send.call_count,1)
            self.assertEqual(send.call_args.args[1],"master")
        for name in self.people:
            self.assertEqual(len(list(player_notices.items(self.db,name).stream())),int(name=="master"))
