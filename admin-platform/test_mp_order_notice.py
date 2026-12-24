import unittest, hmac
from mp_order_notice import order_notice

class Notice(unittest.TestCase):
    def test_notification(self):
        oid="ORD"+"A"*26
        secret="test-local-not-a-live-key"
        msg=f"id:{oid.lower()};request-id:req1;ts:1800000000;"
        signature="ts=1800000000,v1="+hmac.digest(secret.encode(),msg.encode(),"sha256").hex()
        body=dict(live_mode=True,type="order",user_id=123,data={"id":oid})
        params=dict(ids=[oid],request_id="req1",signature=signature,body=body,seller="123",secret=secret,now=1800000000)
        self.assertEqual(order_notice(**params),oid)
        for patch in [dict(ids=[oid,oid]),dict(secret=""),dict(seller="555"),dict(request_id="req2"),
                      dict(now=1800000301),dict(signature=signature+",ts=1800000000"),
                      dict(body=dict(body,live_mode=False)),dict(body=dict(body,data={"id":"other"}))]:
            self.assertIsNone(order_notice(**(params|patch)))

    def test_payment_inbox(self):
        from mp_order_notice import receive
        from flask import Flask,request
        app=Flask(__name__)
        class Fake:
            exists=False
            client=None
            def collection(self,name):
                assert name=="mp_production_notifications"
                return self
            def document(self,key):return self
            def get(self,transaction):return self
            def create(self,doc,row):
                assert not self.exists and row["status"]=="pending_verification"
                self.exists=True
            def _run(self,fn):fn(self)
        repo=Fake()
        repo.client=repo
        secret="test-local-not-a-live-key"
        env=dict(MP_PRODUCTION_SELLER_ID="123",MP_PRODUCTION_WEBHOOK_SECRET=secret)
        sig=hmac.digest(secret.encode(),b"id:777;request-id:req;ts:1800000000;","sha256").hex()
        with app.test_request_context("/?data.id=777",method="POST",
            headers={"x-request-id":"req","x-signature":"ts=1800000000,v1="+sig},
            json=dict(type="payment",user_id=123,data=dict(id=777),live_mode=True)):
            self.assertEqual(receive(repo,request,{},1800000000)[1],503)
            self.assertEqual(receive(repo,request,env,1800001000)[1],401)
            self.assertFalse(repo.exists)
            for _ in range(2):
                self.assertEqual(receive(repo,request,env,1800000000)[1],200)
            self.assertTrue(repo.exists)
