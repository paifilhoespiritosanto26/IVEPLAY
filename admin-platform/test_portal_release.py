"""Exercise ticket, session, order and reservation with in-memory storage."""
import hashlib
import importlib
import os
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch


class Store:
    def __init__(self):
        self.data = {}

    def ref(self, name, key):
        path = (name, key)
        return NS(path=path, get=lambda transaction: NS(to_dict=lambda:self.data.get(path)))

    def create(self, doc, row):
        assert doc.path not in self.data
        self.set(doc, row)

    def set(self, doc, row):
        self.data[doc.path] = row

    def update(self, doc, row):
        self.data[doc.path].update(row)

    def delete(self, doc):
        self.data.pop(doc.path)


class Release(unittest.TestCase):
    def setUp(self):
        self.i, self.s, self.mac = "a"*32, "b"*32, "02:01:02:03:04:05"
        self.enterContext(patch.dict(os.environ, {
            "IVEPLAY_PORTAL_MODE":"premium",
            "IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID":self.i,
            "IVEPLAY_PREMIUM_NEW_FOUNDER_ID":self.s,
            "IVEPLAY_PREMIUM_RECOVERY_MAC":self.mac},clear=True))
        self.store = store = Store()
        self.device = dict(id=self.i, app="premium", owner_id=self.s, key_hash="c"*64,
                           mac=self.mac, blocked=False, license_kind="unknown")
        store.data["installations",self.i] = self.device
        store.data["commercial_mac_customers",self.i] = dict(installation_id=self.i,
            seller_id=self.s,customer_id="cus_simulation",environment="production")
        fake = {"google.cloud":NS(firestore=None),
                "firestore_auth":NS(account_chain=None,ref=Store.ref),
                "firestore_devices":NS(authenticated_device=lambda *a:(None,self.device),
                    digest=lambda s:hashlib.sha256(s.encode()).hexdigest(),state=None),
                "mac_commercial_preflight":NS(verify_commercial_configuration=None),
                "mac_license_transition_preflight":NS(MacTransitionError=ValueError)}
        self.enterContext(patch.dict(sys.modules,fake))
        for name in ("commercial_browser_handoff","mac_commercial_checkout_repository",
                     "portal_release","mac_commercial_order_draft","mac_commercial_pix_binding"):
            sys.modules.pop(name,None)
        module=importlib.import_module("commercial_browser_handoff")
        self.policy=module.portal_release
        self.repo=module.CommercialBrowserRepository(store,clock=lambda:1000)
        self.repo._run=lambda action: action(store)
        self.repo._seller=lambda *a:self.s

    def session(self):
        ticket=self.repo.issue_ticket(self.i,"simulated")["ticket"]
        result=self.repo.redeem_ticket(ticket)
        self.assertRaises(ValueError,self.repo.redeem_ticket,ticket)
        self.key=result["checkout_token"]
        return result

    def stage(self,months):
        return self.repo.stage(self.i,self.key,months,now=1000)

    def reserve(self,oid):
        return self.repo.reserve(oid,self.i,self.key,now=1001,due_date="2027-01-01")

    def test_premium_order_and_repeat(self):
        self.assertEqual(self.session()["available_months"],[3])
        for m in (6,12,True):
            self.assertRaises(ValueError,self.stage,m)
        order=self.stage(3)
        self.assertEqual(order["amount_cents"],500)
        oid=order["order_id"]
        self.assertEqual(self.stage(3)["order_id"],oid)
        self.assertEqual(self.reserve(oid)["value"],5)
        self.assertRaises(ValueError,self.reserve,oid)
        self.assertEqual(self.device["license_kind"],"unknown")

    def test_pause_stale_session(self):
        self.session()
        oid=self.stage(3)["order_id"]
        os.environ["IVEPLAY_PORTAL_MODE"]="paused"
        self.assertRaises(ValueError,self.reserve,oid)
        self.assertEqual(self.session()["available_months"],[])
        self.assertEqual(self.store.data["commercial_mac_orders",oid]["status"],"draft")

    def test_resume_during_pause(self):
        self.session()
        oid=self.stage(3)["order_id"]
        self.reserve(oid)
        os.environ["IVEPLAY_PORTAL_MODE"]="paused"
        resumed=self.session()
        self.assertEqual(resumed["resume_months"],3)
        self.assertEqual(resumed["resume_order_id"],oid)
        self.assertEqual(self.stage(3)["order_id"],oid)
        self.assertRaises(ValueError,self.reserve,oid)

    def test_disabled_and_unknown(self):
        for mode in ("paused","PUBLIC","",None):
            if mode is None:
                del os.environ["IVEPLAY_PORTAL_MODE"]
            else:
                os.environ["IVEPLAY_PORTAL_MODE"]=mode
            self.assertEqual(self.session()["available_months"],[])
            self.assertRaises(ValueError,self.stage,3)

    def test_pilot_isolation(self):
        for k,v in (("app","pro"),("mac","02:00:00:00:00:01"),("owner_id","d"*32),
                    ("id","f"*32),("license_kind","paid"),("recovery_pending",True)):
            self.assertEqual(self.policy.plans(dict(self.device,**{k:v}),self.i),[])
        for cents in (True,500.0,501):
            self.assertFalse(self.policy.permits(self.device,self.i,dict(plan_months=3,amount_cents=cents)))

    def test_public_catalog(self):
        os.environ["IVEPLAY_PORTAL_MODE"]="public"
        for app in ("original","pro","premium","ultra_hd"):
            self.device["app"]=app
            self.assertEqual(self.session()["available_months"],[3,6,12])
            for m,cents in ((3,500),(6,1000),(12,2000)):
                self.assertEqual(self.stage(m)["amount_cents"],cents)
                del self.store.data["commercial_mac_pending",self.i]
        self.device["blocked"]=True
        self.assertRaises(ValueError,self.session)
