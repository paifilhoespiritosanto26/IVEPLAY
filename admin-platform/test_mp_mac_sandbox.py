import hashlib
import hmac
import os
import tempfile
import unittest
from unittest.mock import patch
from contextlib import closing
import mp_mac_sandbox as mp
import test_mp_mac_preview as preview


class SandboxTests(unittest.TestCase):
    def setUp(self):
        directory=tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        env=patch.dict(os.environ,dict(MP_TEST_DB=directory.name+"/orders.sqlite",
            IVEPLAY_MP_MAC_SANDBOX="yes",MP_TEST_INSTALLATION="a"*32,
            MP_TRIAL_SELLER="23",MP_TRIAL_TOKEN="fake",IVEPLAY_MP_WEBHOOK_SECRET="x"*32))
        env.start()
        self.addCleanup(env.stop)
        self.fixture=preview.PreviewTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.client=self.fixture.client
        self.device=dict(app="original",owner_id="chef",mac="02:00:00:00:00:01",
                         key_hash="e"*64,blocked=False)
        self.fixture.repo._device.return_value=self.device
        self.now=1800000000
        self.oid="ORDTST"+"A"*26
        self.url="https://www.mercadopago.com.br/checkout/v1/redirect?order_id="+self.oid
        self.orders=[]
        self.changes={}
        self.tags=["test_user"]
        self.reads=0
        provider=patch.object(mp,"api",side_effect=self.provider)
        self.api=provider.start()
        self.addCleanup(provider.stop)

    def provider(self,path,payload=None,key=None):
        if path=="/users/me":
            return dict(id=23,tags=self.tags)
        if path=="/v1/orders":
            self.assertTrue(key)
            self.assertNotIn(self.fixture.data["installation_id"],str(payload))
            self.assertNotIn("b"*43,str(payload))
            self.orders.append(payload)
            return dict(payload,id=self.oid,user_id=23,currency="BRL",live_mode=False,
                        status="created",checkout_url=self.url)
        self.assertEqual(path,"/v1/orders/"+self.oid)
        self.reads+=1
        data=dict(self.orders[-1],id=self.oid,user_id=23,currency="BRL",live_mode=False,
                  status="processed",status_detail="accredited",
                  total_paid_amount=self.orders[-1]["total_amount"])
        data.update(self.changes)
        return data

    def post(self,suffix="",**fields):
        return self.client.post(mp.PREFIX+"test"+suffix,json={**self.fixture.data,**fields},
                                headers=self.fixture.headers)

    def notify(self,age=0,signature=None,**changes):
        ts=self.now-age
        msg=f"id:{self.oid.lower()};request-id:req;ts:{ts};"
        digest=signature or hmac.new(b"x"*32,msg.encode(),hashlib.sha256).hexdigest()
        event=dict(type="order",action="order.processed",user_id=23,live_mode=False,data=dict(id=self.oid))
        event.update(changes)
        return self.client.post(mp.PREFIX+"test-webhook?data.id="+self.oid,json=event,
                headers={"x-request-id":"req","x-signature":f"ts={ts},v1={digest}"}).status_code

    def test_duplicate_click_and_notification(self):
        for _ in range(2):
            self.assertEqual(self.post().get_json()["checkout_url"],self.url)
        self.assertEqual(len(self.orders),1)
        self.assertFalse(self.post("-status").get_json()["simulated_active"])
        self.assertEqual(self.notify(),204)
        self.assertEqual(self.notify(),204)
        self.assertEqual(self.reads,1)
        result=self.post("-status").get_json()
        self.assertTrue(result["simulated_active"])
        self.assertFalse(result["access_granted"])
        self.assertFalse(self.post("-status",plan_months=6).get_json()["simulated_active"])
        self.assertEqual(self.post().status_code,409)
        with closing(mp.database()) as db:
            self.assertEqual(db.execute("SELECT SUM(confirmed) FROM mp_test_orders").fetchone()[0],1)

    def test_receipt_survives_session_not_transfer(self):
        self.device.update(license_kind="paid",expires_at=self.now+12345)
        self.assertEqual(self.post().status_code,200)
        self.assertEqual(self.notify(),204)
        self.fixture.headers={"Authorization":"Bearer "+"z"*43}
        result=self.post("-status").get_json()
        self.assertEqual(result["simulated_operation"],"renewal")
        self.assertEqual(result["simulated_expires_at"],self.now+12345+90*86400)
        self.assertFalse(result["access_granted"])
        self.assertEqual(self.device["expires_at"],self.now+12345)
        for key,value in [("app","premium"),("owner_id","other"),("mac","02:00:00:00:00:02"),
                          ("key_hash","c"*64),("expires_at",self.now+23456)]:
            with patch.dict(self.device,{key:value}):
                self.assertFalse(self.post("-status").get_json()["simulated_active"])
        for key in ("blocked","retired","recovery_pending"):
            with patch.dict(self.device,{key:True}):
                self.assertEqual(self.post("-status").status_code,409)

    def test_gate(self):
        self.assertEqual(self.post(installation_id="d"*32).status_code,403)
        self.assertEqual(self.post(amount_cents=1).status_code,409)
        for name in ["IVEPLAY_MP_MAC_SANDBOX","MP_TRIAL_TOKEN","IVEPLAY_MP_WEBHOOK_SECRET","MP_TEST_DB"]:
            with patch.dict(os.environ,{name:""}):
                self.assertEqual(self.post().status_code,404)
        self.api.assert_not_called()

    def test_reject_production_seller(self):
        self.tags=[]
        self.assertEqual(self.post().status_code,409)
        self.assertFalse(self.orders)

    def test_invalid_notification(self):
        self.assertEqual(self.notify(signature="0"*64),401)
        self.assertEqual(self.notify(age=301),401)
        self.assertEqual(self.notify(live_mode=True),422)
        self.assertEqual(self.notify(user_id=42),422)
        self.assertEqual(self.notify(data={"id":"other"}),422)
        self.assertEqual(self.notify(),503)
        self.api.assert_not_called()

    def test_invalid_provider_response(self):
        self.assertEqual(self.post().status_code,200)
        for field,value in [("live_mode",True),("total_paid_amount","4.99"),("total_amount","15.00"),
                            ("user_id",22),("external_reference","other"),("currency","USD"),
                            ("status","pending"),("status_detail","other"),("id","different"),
                            ("refunded_amount","1.00"),("transactions",{"refunds":[{}]})]:
            with self.subTest(field=field):
                self.changes={field:value}
                self.assertEqual(self.notify(),409)
                self.assertFalse(self.post("-status").get_json()["simulated_active"])

    def test_wrong_destination(self):
        for url in [self.url.replace(".com.br",".com.br.invalid"),self.url+"&next=bad",
                    self.url+"&order_id="+self.oid,self.url.replace("ORDTST","ORDPRO")]:
            self.assertFalse(mp.valid_url(url,self.oid))

    def test_apps_and_terms(self):
        for i,app in enumerate(mp.catalog.APPS):
            self.device["app"]=app
            for months,amount in [(3,"5.00"),(6,"10.00"),(12,"20.00")]:
                self.oid="ORDTST"+str(100*i+months).zfill(26)
                self.url="https://www.mercadopago.com.br/checkout/v1/redirect?order_id="+self.oid
                self.assertEqual(self.post(plan_months=months).status_code,200)
                self.assertEqual(self.orders[-1]["total_amount"],amount)
                self.assertEqual(self.notify(),204)
                result=self.post("-status",plan_months=months).get_json()
                self.assertTrue(result["simulated_active"])
                self.assertEqual(result["app"],app)
                self.assertEqual(result["simulated_expires_at"],self.now+{3:90,6:180,12:365}[months]*86400)
