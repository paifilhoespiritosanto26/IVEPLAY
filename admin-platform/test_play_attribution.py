"""Run the real referral and registration functions against disposable memory."""
from dataclasses import replace
import importlib
import os,sys
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlsplit,parse_qs
import play_attribution as p


class DB(dict):
    project="demo-iveplay"
    def transaction(self):
        return self
    def create(self,ref,data):
        if ref.key in self:
            raise ValueError("duplicate")
        self[ref.key]=data
    def doc(self,name,id):
        key=name,id
        return NS(id=id,key=key,get=lambda transaction:NS(to_dict=lambda:self.get(key),exists=key in self))


class Flow(TestCase):
    def setUp(self):
        self.db=DB()
        auth=NS(ref=lambda db,c,i:db.doc(c,i),session_actor=lambda db,tx,t,now:(t,{}),
                account_chain=lambda db,tx,i,t:None,AuthError=RuntimeError)
        modules={"google.cloud":NS(firestore=NS(transactional=lambda fn:fn)),"firestore_auth":auth}
        scope=patch.dict(sys.modules,modules)
        scope.start()
        self.addCleanup(scope.stop)
        for mod in ("firestore_devices","firestore_referrals"):
            sys.modules.pop(mod,None)
        env=patch.dict(os.environ,FIRESTORE_EMULATOR_HOST="localhost:8080")
        env.start()
        self.addCleanup(env.stop)
        issue=importlib.import_module("firestore_referrals").get_or_create_code
        self.devices=importlib.import_module("firestore_devices")
        self.direct=issue(self.db,"founder")["code"]
        self.seller=issue(self.db,"shop")["code"]
        self.packages={app:"test.ive."+app for app in p.APPS}
        self.accounts={"founder":"own","shop":"independent"}
        self.receipts={}
        self.used=set()

    def referrer(self,app):
        link=p.play_link(app,self.packages,self.seller)
        args=parse_qs(urlsplit(link).query)
        self.assertEqual(args["id"],[self.packages[app]])
        return args["referrer"][0]

    def register(self,app,raw):
        result=p.register_in_demo(self.db,app,"a"*64,"b"*64,raw,self.direct)
        return self.db["installations",result["id"]]

    def prepare(self,row):
        o=p.new_order(row,self.packages,"fixture","three_months",500,p.merchant_lookup("founder",self.accounts))
        return o,p.VerifiedPurchase("fixture-"+o.id,o.id,o.provider,o.merchant,o.package,o.product,"BRL",500,"PAID")

    def commit(self,order,key):
        if key in self.receipts:
            if self.receipts[key]!=order.id:
                raise ValueError("payment reuse")
            return False
        if order.id in self.used:
            raise ValueError("order reuse")
        self.receipts[key]=order.id
        self.used.add(order.id)
        # Fixture entitlement only. No real payment, plan or license writes.
        self.db["installations",order.installation].update(license_kind="paid",expires_at=2000000000)
        return True

    def test_four_apps(self):
        for app in p.APPS:
            row=self.register(app,self.referrer(app))
            self.assertEqual(row["owner_id"],"shop")
            o,v=self.prepare(row)
            self.assertEqual(o.merchant,"independent")
            self.assertFalse(self.devices.state(row,1900000000)["active"])
            self.assertTrue(p.verify_and_apply(o,v,row,p.merchant_lookup("founder",self.accounts),self.commit))
            self.assertFalse(p.verify_and_apply(o,v,row,p.merchant_lookup("founder",self.accounts),self.commit))
            self.assertTrue(self.devices.state(row,1900000000)["active"])
            again=self.register(app,"utm_source=google-play&utm_medium=organic")
            self.assertEqual((again["mac"],again["owner_id"]),(o.mac,"shop"))
        self.assertEqual(len(self.receipts),4)

    def test_organic(self):
        row=self.register("original","utm_source=google-play&utm_medium=organic")
        self.assertEqual(self.prepare(row)[0].merchant,"own")

    def test_broken(self):
        raw=self.referrer("pro")
        for bad in [None,"",raw+"&ive_ref="+self.direct,raw[:-2],self.referrer("premium"),"utm_medium=organic"]:
            with self.assertRaises(ValueError):
                self.register("pro",bad)
        del self.db["referral_codes",self.seller]
        with self.assertRaises(self.devices.ReferralError):
            self.register("pro",raw)
        self.assertFalse(any(k[0]=="installations" for k in self.db))

    def test_mismatch(self):
        row=self.register("pro",self.referrer("pro"))
        o,v=self.prepare(row)
        for change in [dict(status="PENDING"),dict(status="REFUNDED"),dict(merchant="own"),
                       dict(cents=499),dict(package="test.ive.premium"),dict(currency="USD"),
                       dict(order="unknown"),dict(product="year"),dict(provider="other")]:
            with self.assertRaises(ValueError):
                p.verify_and_apply(o,replace(v,**change),row,p.merchant_lookup("founder",self.accounts),self.commit)
        for change in [dict(mac="bad"),dict(blocked=True),dict(owner_id="founder")]:
            with self.assertRaises(ValueError):
                p.verify_and_apply(o,v,{**row,**change},p.merchant_lookup("founder",self.accounts),self.commit)
        self.accounts["shop"]="own"
        with self.assertRaises(ValueError):
            self.prepare(row)
        self.accounts.pop("shop")
        with self.assertRaises(ValueError):
            self.prepare(row)
        self.assertFalse(self.receipts)

    def test_payment_reuse(self):
        row=self.register("pro",self.referrer("pro"))
        first,v=self.prepare(row)
        second,w=self.prepare(row)
        lookup=p.merchant_lookup("founder",self.accounts)
        p.verify_and_apply(first,v,row,lookup,self.commit)
        with self.assertRaises(ValueError):
            p.verify_and_apply(second,replace(w,payment=v.payment),row,lookup,self.commit)
        with self.assertRaises(ValueError):
            p.verify_and_apply(first,replace(v,payment="another"),row,lookup,self.commit)

    def test_real_db_blocked(self):
        self.db.project="real"
        with self.assertRaises(ValueError):
            self.register("pro",self.referrer("pro"))
