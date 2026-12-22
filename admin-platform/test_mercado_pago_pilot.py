"""In-memory integration with actual device registration, quote, ticket and status."""
import os,sys,time,importlib,hmac
from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace as NS
from urllib.parse import urlsplit,parse_qs
from cryptography.fernet import Fernet
from mercado_pago_pilot import Pilot


class DB(dict):
    project="demo-iveplay"
    def transaction(self):return self
    def collection(self,k):return NS(document=lambda i:self.ref(k,i))
    def ref(self,k,i):
        key=(k,i)
        return NS(id=i,key=key,get=lambda transaction=None:NS(exists=key in self,to_dict=lambda:self.get(key)),
                  create=lambda v:self.create(NS(key=key),v),update=lambda v:self[key].update(v))
    def create(self,d,v):
        if d.key in self:raise ValueError()
        self[d.key]=v
    def set(self,d,v):self[d.key]=v
    def delete(self,d):self.pop(d.key,None)
    def update(self,d,v):self[d.key].update(v)


class MP(TestCase):
    def setUp(self):
        self.db=DB()
        self.actor=dict(role="master_revenda",mode="credits")
        auth=NS(ref=lambda db,k,i:db.ref(k,i),session_actor=lambda db,tx,t,now:(t,self.actor),
                account_chain=lambda db,tx,i,t:{i:self.actor},AuthError=RuntimeError)
        scope=patch.dict(sys.modules,{"google.cloud":NS(firestore=NS(transactional=lambda fn:fn)),
                                     "firestore_auth":auth})
        scope.start()
        self.addCleanup(scope.stop)
        for m in ("firestore_devices","firestore_referrals"):sys.modules.pop(m,None)
        self.devices=importlib.import_module("firestore_devices")
        env=patch.dict(os.environ,FIRESTORE_EMULATOR_HOST="localhost:8080")
        env.start()
        self.addCleanup(env.stop)
        self.env=dict(IVEPLAY_MP_TEST_SELLER_ID="20",IVEPLAY_MP_TEST_BUYER_EMAIL="buyer@example.invalid",IVEPLAY_MP_MODE="sandbox",IVEPLAY_MP_CLIENT_ID="123",IVEPLAY_MP_CLIENT_SECRET="fake",
            IVEPLAY_MP_ENCRYPTION_KEY=Fernet.generate_key().decode(),IVEPLAY_MP_FOUNDER_USER_ID="10",
            IVEPLAY_MP_ORIGIN="https://example.invalid",IVEPLAY_MP_WEBHOOK_SECRET="x"*32)
        self.mp=Pilot(self.db,self.env,self.transport)
        self.uid="20"
        self.pid="ORDTST01KS5AJ6HTK2HRQ3XJ3C2JCKP9"
        self.pay=dict(type="online",status="processed",status_detail="accredited",id=self.pid,
            total_amount="5.00",total_paid_amount="5.00",currency="BRL",user_id="20")
        self.db["credit_wallets","shop"]={"balance":1}
        self.db["seller_profiles","shop"]=dict(enabled=True,annual_price_cents=2000,public_id="p"*24)
        self.db["storefront_ids","p"*24]={"seller_id":"shop"}
        ref=importlib.import_module("firestore_referrals").get_or_create_code(self.db,"shop")
        self.device=self.devices.register(self.db,"pro","a"*64,referral_code=ref["code"])["id"]

    def transport(self,path,body,token=None):
        if path=="/oauth/token":
            self.assertIs(body["test_token"],True)
            return dict(user_id=self.uid,access_token="test",expires_in=600,refresh_token="renew",scope="offline_access")
        self.assertEqual(token,"test")
        if path=="/v1/orders":
            self.assertFalse({"marketplace_fee","application_fee","splits"} & body.keys())
            self.assertEqual(body["items"][0]["unit_price"],"5.00")
            self.assertEqual(body["processing_mode"],"manual")
            self.assertEqual(body["payer"]["email"],"buyer@example.invalid")
            self.pay["external_reference"]=body["external_reference"]
            return dict(self.pay,status="created",total_paid_amount="0.00",
                        checkout_url="https://www.mercadopago.com.br/checkout/v1/redirect?order_id="+self.pid+getattr(self,"extra",""))
        self.assertEqual(path,"/v1/orders/"+self.pid)
        return self.pay

    def connect(self,sid="shop"):
        url,cookie=self.mp.begin(sid)
        args=parse_qs(urlsplit(url).query)
        self.assertEqual(args["code_challenge_method"],["S256"])
        state=args["state"][0]
        self.mp.connect(state,cookie,"fixture")
        return state,cookie

    def checkout(self):
        self.connect()
        ticket=self.devices.issue_activation_portal_ticket(self.db,self.device,"a"*64)["ticket"]
        self.mp.checkout(ticket,3)

    def notify(self,secret=None):
        ts=int(time.time())
        sig=hmac.digest((secret or self.mp.hook).encode(),f"id:{self.pid.lower()};request-id:req;ts:{ts};".encode(),"sha256").hex()
        return self.mp.notify(f"ts={ts},v1={sig}","req",self.pid,dict(type="order",application_id="123",data={"id":self.pid},live_mode=False,user_id=20))

    def test_activation(self):
        self.checkout()
        self.assertTrue(self.notify())
        self.assertFalse(self.notify())
        self.assertTrue(self.devices.status(self.db,self.device,"a"*64)["active"])
        self.assertEqual(self.db["credit_wallets","shop"]["balance"],0)

    def test_invalid_payment(self):
        self.checkout()
        with self.assertRaises(ValueError):self.notify("wrong")
        for change in [dict(total_amount="4"),dict(user_id="10"),dict(live_mode=True),
                       dict(refunded_amount="1"),dict(currency="USD"),dict(total_paid_amount="4.99"),dict(status_detail="pending"),dict(id="other")]:
            with patch.dict(self.pay,change),self.assertRaises(ValueError):self.notify()
        self.pay["status"]="pending"
        self.assertFalse(self.notify())
        self.assertFalse(self.devices.status(self.db,self.device,"a"*64)["active"])
        self.assertEqual(self.db["credit_wallets","shop"]["balance"],1)

    def test_oauth(self):
        state,cookie=self.connect()
        with self.assertRaises(ValueError):self.mp.connect(state,cookie,"again")
        with self.assertRaises(ValueError):self.connect("another")
        self.db["mp_connections","shop"]["expires"]=0
        self.assertEqual(self.mp.token("shop","20"),"test")

    def test_no_founder(self):
        self.uid="10"
        with self.assertRaises(ValueError):self.connect()

    def test_monthly(self):
        self.actor.update(mode="monthly",expires_at=int(time.time())+86400)
        self.checkout()
        self.assertTrue(self.notify())
        self.assertEqual(self.db["credit_wallets","shop"]["balance"],1)

    def test_no_live_db(self):
        self.db.project="production"
        with self.assertRaises(ValueError):Pilot(self.db,self.env)

    def test_missing_credit(self):
        self.db["credit_wallets","shop"]["balance"]=0
        with self.assertRaises(ValueError):self.checkout()
        self.assertNotIn("external_reference",self.pay)

    def test_browser_binding(self):
        url,cookie=self.mp.begin("shop")
        state=parse_qs(urlsplit(url).query)["state"][0]
        with self.assertRaises(ValueError):self.mp.connect(state,"wrong","fixture")
        self.assertNotIn(("mp_connections","shop"),self.db)

    def test_changed_installation(self):
        self.checkout()
        self.db["installations",self.device]["owner_id"]="other"
        with self.assertRaises(ValueError):self.notify()
        self.assertEqual(self.db["credit_wallets","shop"]["balance"],1)

    def test_unrelated_order(self):
        self.checkout()
        self.db["activation_checkout_orders",self.pay["external_reference"]]["mp_order"]="different"
        with self.assertRaises(ValueError):self.notify()
        self.assertEqual(self.db["credit_wallets","shop"]["balance"],1)

    def test_production_id(self):
        self.pid=self.pid.replace("ORDTST","ORD")
        self.pay["id"]=self.pid
        with self.assertRaises(ValueError):self.checkout()

    def test_no_buyer(self):
        self.mp.buyer=""
        with self.assertRaises(ValueError):self.checkout()
        self.assertNotIn("external_reference",self.pay)

    def test_other_seller(self):
        self.uid="30"
        with self.assertRaises(ValueError):self.connect()

    def test_http_idempotency(self):
        from mercado_pago_pilot import send
        with patch("urllib.request.build_opener") as build:
            response=build.return_value.open.return_value.__enter__.return_value
            response.status=201
            response.read.return_value=b"{}"
            for _ in range(2):
                send("/v1/orders",{"external_reference":"a"*64},"test")
            calls=build.return_value.open.call_args_list
            keys=[call.args[0].get_header("X-idempotency-key") for call in calls]
            self.assertTrue(keys[0])
            self.assertEqual(keys[0],keys[1])
            with self.assertRaises(ValueError):send("/v1/orders/ORD123",None,"test")

    def test_provider_preference(self):
        self.extra="&pref_id=20-demo"
        self.checkout()
        self.assertTrue(self.notify())

    def test_foreign_redirect(self):
        self.extra="&pref_id=20-demo&next=https://example.invalid"
        with self.assertRaises(ValueError):self.checkout()
