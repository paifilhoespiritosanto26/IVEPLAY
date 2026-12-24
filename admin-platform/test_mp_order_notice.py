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
