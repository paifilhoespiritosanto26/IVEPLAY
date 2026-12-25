import unittest
import mp_orders as mp

class Orders(unittest.TestCase):
    def setUp(self):
        self.ref='iveplay-'+'a'*32
        self.oid='ORD'+'1'*26
        self.url='https://www.mercadopago.com.br/checkout/v1/redirect?order_id='+self.oid
        self.profile=dict(id=123,site_id='MLB',tags=[],status=dict(site_status='active'))
        self.order=dict(id=self.oid,status='created',user_id=123,currency='BRL',type='online',
          processing_mode='manual',external_reference=self.ref,total_amount='5.00',checkout_url=self.url)
        self.writes=[]
    def fake(self,path,data=None,key=None):
        if path=='/users/me':return self.profile
        if data:self.writes.append((data,key))
        return self.order
    def start(self):
        return mp.create('123','original',3,'user@example.org',self.ref,self.fake)
    def test_catalog(self):
        for app in mp.APPS:
            for months,cents in mp.PLANS.items():
                self.assertEqual(mp.draft(app,months,'user@example.org',self.ref)['total_amount'],f'{cents//100}.00')
    def test_test_user_denied_before_post(self):
        self.profile['tags']=['test_user']
        self.assertRaises(mp.Unavailable,self.start)
        self.assertFalse(self.writes)
    def test_idempotency(self):
        self.assertEqual(self.start(),(self.oid,self.url))
        self.start()
        self.assertEqual(self.writes[0],self.writes[1])
    def test_reject(self):
        for key,bad in [('user_id',456),('total_amount','5.79'),('currency','USD'),('external_reference','bad'),('live_mode',False),('checkout_url',self.url.replace('www.','attacker.')),('id','ORDTST'+'1'*26)]:
            value=self.order.get(key,True)
            self.order[key]=bad
            self.assertRaises(mp.Unavailable,self.start)
            self.order[key]=value
    def test_paid(self):
        check=lambda:mp.inspect_order(self.oid,'123',self.ref,3,self.fake)
        self.assertEqual(check()["status"],"pending")
        self.order.update(status='processed',status_detail='accredited',total_paid_amount='5.00')
        self.assertRaises(mp.Unavailable,check)
        self.order["transactions"]={"payments":[dict(id="PAY"+"2"*26,status="processed",
            status_detail="accredited",amount="5.00",paid_amount="5.00")]}
        self.assertEqual(check()["status"],"paid")
        self.order.update(refunded_amount='0.01')
        self.assertRaises(mp.Unavailable,check)
