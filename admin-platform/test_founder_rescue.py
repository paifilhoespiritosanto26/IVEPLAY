import os
import time
import uuid
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask
from google.cloud import firestore
import firestore_auth as auth
from firestore_api_pilot import create_app
from firestore_catalog_limits import CatalogLimits
import founder_rescue as rescue


class Observation(unittest.TestCase):
    def test_only_outcomes_and_retry_time(self):
        now = [30]
        recent = rescue.RecentReads(lambda: now[0])
        self.assertIsNone(recent.snapshot())
        recent.record(429, "20")
        now[0] += 3
        recent.record(400)
        self.assertEqual(recent.snapshot(), dict(code=429, seconds_ago=3, retry_seconds=17))
        recent.record(200)
        self.assertEqual(recent.snapshot()["code"], 200)
        now[0] += 300
        self.assertIsNone(recent.snapshot())


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "Disposable Firestore only")
class FounderRescue(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, IVEPLAY_FOUNDER_SALE_INBOX="yes",
            IVEPLAY_INBOX_PANEL_FOUNDER_ID="owner", IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="seller"))
        self.panel, self.commercial = [firestore.Client(project="demo-sos-"+uuid.uuid4().hex[:9]) for _ in range(2)]
        for db, uid in ((self.panel,"owner"),(self.commercial,"seller")):
            self.addCleanup(db.close)
            db.document("system/super_admin").set(dict(account_id=uid))
            db.document("accounts/"+uid).set(dict(id=uid,role="super_admin",status="active",source="commercial_bootstrap_v1"))
        self.panel.document("accounts/child").set(dict(role="chef_master",status="active",parent_id="owner"))
        self.now = int(time.time())
        self.control = self.panel.document("system/private_pilot_budget_v1")
        self.control.set(dict(enabled=True,remaining=0))
        self.counter = self.panel.document("device_request_limits/catalog_minute_status")
        self.sample = self.commercial.document("installations/demo")
        self.sample.set(dict(app="pro",mac="02:AA:BB:CC:DD:EE",license_kind="paid",blocked=False,
                             owner_id="seller",expires_at=self.now+900,key_hash="private_value"))
        self.app = create_app(self.panel)
        rescue.register(self.app, self.panel)
        device = Flask("device")
        self.limits = CatalogLimits(self.panel, lambda:601)
        device.extensions["catalog_limits"] = self.limits
        @device.get("/status")
        def status():
            return "ok", 429, {"Retry-After":"25"}
        rescue.observe(self.app,device)
        self.device = device.test_client()
        self.app.extensions.update(iveplay_catalog_client=self.panel,
            iveplay_commercial_scheduler=SimpleNamespace(ready=lambda:True,client=self.commercial),
            iveplay_commercial_checkout=SimpleNamespace(extensions=dict(iveplay_catalog_status=True)))
        self.http=self.app.test_client()
        self.url="/api/founder/rescue"
        self.key="a"*43
        self.session=self.panel.document("sessions/"+auth.digest(self.key))
        self.session.set(dict(account_id="owner",expires_at=self.now+600))
        self.headers={"Authorization":"Bearer "+self.key}

    def get(self):
        return self.http.get(self.url,headers=self.headers)

    def test_verified_owner_only(self):
        self.assertEqual(self.http.get(self.url).status_code,403)
        self.assertEqual(self.http.post(self.url,headers=self.headers).status_code,405)
        self.assertEqual(self.http.get(self.url+"?mac=demo",headers=self.headers).status_code,400)
        self.session.update({"account_id":"child"})
        self.assertEqual(self.get().status_code,403)
        self.session.update({"account_id":"owner","expires_at":self.now-10})
        self.assertEqual(self.get().status_code,403)
        self.session.update({"expires_at":self.now+600})
        self.panel.document("system/super_admin").set({"account_id":"other"})
        self.assertEqual(self.get().status_code,403)

    def test_read_only_and_redacted(self):
        before=[doc.get().update_time for doc in (self.control,self.sample,self.session)]
        self.assertFalse(self.counter.get().exists)
        for _ in range(3):
            result=self.get()
            self.assertEqual(result.status_code,200)
            self.assertTrue(result.cache_control.no_store)
            self.assertEqual(result.json,dict(checked_at=result.json["checked_at"],license="active_sample",
                                             admission="available",retry_seconds=0,last_read=None))
        self.assertEqual(before,[doc.get().update_time for doc in (self.control,self.sample,self.session)])
        self.assertFalse(self.counter.get().exists)
        self.assertFalse(self.limits.lanes)
        self.assertEqual(self.device.get("/status").status_code,429)
        self.assertEqual(self.get().json["last_read"]["code"],429)

    def test_worker_and_counter(self):
        self.counter.set(dict(minute=10,used=120))
        ts=self.counter.get().update_time
        self.assertEqual(self.limits.status_capacity(),("limited",59))
        self.assertEqual(self.counter.get().update_time,ts)
        self.limits.lanes["status"]=dict(minute=10,retry_at=0,left=2,spent=False)
        self.assertEqual(self.limits.status_capacity(),("available",0))
        self.limits.lanes.clear()
        self.control.update({"enabled":False})
        self.assertEqual(self.get().json["admission"],"paused")
        self.control.update({"enabled":True})
        self.counter.set(dict(minute=10,used=-1))
        self.assertEqual(self.get().json["admission"],"unavailable")
        self.counter.set(dict(minute=9,used=120))
        self.assertEqual(self.get().json["admission"],"available")

    def test_no_false_recovery(self):
        for field, value in (("blocked",True),("recovery_pending",True),("retired",True),("archived_at",1),
                             ("owner_id","other"),("expires_at",self.now-5),("license_kind","trial")):
            old=self.sample.get().to_dict()
            self.sample.update({field:value})
            self.assertEqual(self.get().json["license"],"no_sample")
            self.sample.set(old)
        self.app.extensions["iveplay_commercial_scheduler"].ready=lambda:False
        self.assertEqual(self.get().json["license"],"unavailable")
