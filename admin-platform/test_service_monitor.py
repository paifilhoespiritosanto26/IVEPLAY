import os
import time
import uuid
import unittest
from unittest.mock import patch
from types import SimpleNamespace

from flask import Flask
from google.cloud import firestore
import firestore_auth as auth
from firestore_api_pilot import create_app
import founder_rescue
import service_monitor as mon


class State(unittest.TestCase):
    def test_no_single_429_two_checks_and_recovery(self):
        row = mon.transition(None, "limited", 1200)
        self.assertEqual(row["state"],"checking")
        self.assertIs(mon.transition(row,"limited",1202),row)
        row = mon.transition(row, None,1320)
        self.assertEqual((row["state"],row["events"]),("ok",[]))
        for at, issue, status in ((1440,"paused","checking"),(1560,"paused","incident"),
                (1680,"paused","incident"),(1800,None,"recovering"),(1920,"licenses","incident"),
                (2040,None,"recovering"),(2160,None,"ok")):
            row = mon.transition(row,issue,at)
            self.assertEqual(row["state"],status)
        self.assertEqual([r["kind"] for r in row["events"]],["recovery","incident"])
        self.assertEqual(row["events"][0]["start"],1440)
        self.assertEqual(mon.snapshot(row,2160)["recovered_at"],2160)

    def test_gap_stale_and_bounded_history(self):
        row=mon.transition(None,"portal",900)
        self.assertEqual(mon.snapshot(row,1400)["state"],"stale")
        row=mon.transition(row,"portal",1400)
        self.assertEqual(row["state"],"checking")
        self.assertEqual(row["events"][0]["kind"],"gap")
        for i in range(1,23):
            row=mon.transition(row,None,1400+720*i)
        self.assertEqual(len(row["events"]),10)

    def test_public_output_is_aggregate_only(self):
        app=Flask("monitor")
        mon.install(app,None)
        m=app.extensions["panel_monitor"]
        now=int(time.time())
        m.data=dict(mon.transition(None,"licenses",now),private="secret")
        with patch.object(m,"start"),patch("service_monitor.save",side_effect=AssertionError):
            r=app.test_client().get("/health/monitor")
            self.assertTrue(r.cache_control.no_store)
            self.assertEqual(r.json["service"],"licenses")
            self.assertNotIn("secret",r.text)
            self.assertNotIn("events",r.json)
            self.assertNotIn("reason",r.json)


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"Local emulator required")
class Storage(unittest.TestCase):
    def setUp(self):
        self.db=db=firestore.Client(project="demo-alert-"+uuid.uuid4().hex[:10])
        self.addCleanup(db.close)
        self.app=app=create_app(db)
        founder_rescue.register(app,db)
        mon.install(app,db)
        self.monitor=app.extensions["panel_monitor"]
        self.enterContext(patch.object(self.monitor,"start"))
        self.client=app.test_client()
        self.path="/api/founder/rescue/history"
        self.now=int(time.time())
        db.document("system/super_admin").set(dict(account_id="owner"))
        db.document("accounts/owner").set(dict(role="super_admin",status="active",parent_id=None))
        self.token="a"*43
        self.doc=db.document("sessions/"+auth.digest(self.token))
        self.doc.set(dict(account_id="owner",expires_at=self.now+600))
        self.headers={"Authorization":"Bearer "+self.token}

    def test_owner_history_only(self):
        self.assertEqual(self.client.get(self.path).status_code,403)
        self.monitor.data=mon.transition(None, "limited",self.now)
        r=self.client.get(self.path,headers=self.headers)
        self.assertEqual(r.json["reason"],"limited")
        self.assertTrue(r.cache_control.no_store)
        self.db.document("accounts/staff").set(dict(role="chef_master",parent_id="owner",status="active"))
        self.doc.update({"account_id":"staff"})
        self.assertEqual(self.client.get(self.path,headers=self.headers).status_code,403)

    def test_history_persists_after_restart(self):
        first=mon.save(self.db,"licenses",1200)
        self.assertEqual(first["state"],"checking")
        self.assertEqual(mon.save(self.db,"licenses",1201),first)
        self.assertEqual(mon.save(self.db,"limited",1320)["state"],"incident")
        later=mon.save(self.db,None,1920)
        self.assertEqual(later["state"],"recovering")
        self.assertEqual(later["events"][0]["kind"],"gap")
        self.assertEqual(mon.save(self.db,None,2040)["state"],"ok")
        self.assertEqual(self.db.document("panel_service_health/current_v1").get().to_dict()["state"],"ok")

    def test_no_license_or_quota_write_and_no_customer_data(self):
        from firestore_catalog_limits import CatalogLimits
        self.db.document("system/commercial_guard").set({"purpose":"iveplay-commercial","synthetic_data_only":False})
        control=self.db.document("system/private_pilot_budget_v1")
        control.set(dict(enabled=True, remaining=0))
        recent=founder_rescue.RecentReads()
        self.app.extensions.update(iveplay_catalog_client=self.db,
           rescue_device=(CatalogLimits(self.db),recent),
           iveplay_commercial_scheduler=SimpleNamespace(ready=lambda:True,client=self.db),
           iveplay_commercial_checkout=SimpleNamespace(extensions={"iveplay_catalog_status":True}))
        before=control.get().update_time
        self.monitor.tick()
        self.assertEqual(self.monitor.report()["state"],"ok")
        self.assertEqual(control.get().update_time,before)
        self.assertFalse(list(self.db.collection("device_request_limits").stream()))
        self.assertFalse(list(self.db.collection("installations").stream()))
        recent.record(429,40)
        self.assertEqual(mon.sample(self.app,self.db),"limited")
        control.update({"enabled":False})
        self.assertEqual(mon.sample(self.app,self.db),"paused")
        self.app.extensions.pop("iveplay_catalog_client")
        self.assertEqual(mon.sample(self.app,self.db),"catalog")
