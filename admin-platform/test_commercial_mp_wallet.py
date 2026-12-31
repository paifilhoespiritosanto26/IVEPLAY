"""No external authorizations, credentials, charges or payouts."""
import os
import unittest
import time
from urllib.parse import parse_qs,urlsplit
from unittest.mock import patch,MagicMock
from cryptography.fernet import Fernet
import mp_wallet as w
import mp_merchants as merchants
import mp_orders as mp


class Database:
    def __init__(self):
        self.data={}
        self.pending=[]
    def collection(self,name):
        self.name=name
        return self
    def document(self,key):
        return self.name,key
    def set(self,key,data,merge=False):
        self.data[key]=dict(self.data.get(key,{}) if merge else {},**data)
    def update(self,key,data):
        self.set(key,data,True)
    def delete(self,key):
        del self.data[key]
    def where(self,*args):
        return self
    def limit(self,n):
        return self
    def stream(self,**kwargs):
        return self.pending


class Wallet(unittest.TestCase):
    def setUp(self):
        self.db=Database()
        self.owner="a"*32
        self.now=int(time.time())
        self.token="APP_USR-fake-only"
        for item in [
            patch.dict(os.environ,dict(MP_CLIENT_ID="12345",MP_CLIENT_SECRET="test-only-"*3,
                MP_WALLET_KEY=Fernet.generate_key().decode(),MP_PRODUCTION_SELLER_ID="555",
                IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="founder",IVEPLAY_INBOX_PANEL_FOUNDER_ID="panel"),clear=True),
            patch.object(w,"owner_valid",return_value=True),
            patch.object(w,"read",side_effect=lambda key,tx=None:self.db.data.get(key,{})),
            patch.object(w,"run",side_effect=lambda db,fn:fn(db)),
            patch.object(w,"exchange",return_value=("123456",self.token,3600))]:
            item.start()
            self.addCleanup(item.stop)

    def begin(self,owner):
        url,cookie=w.start(self.db,owner,"session",self.now)
        params=parse_qs(urlsplit(url).query)
        self.assertEqual(params["code_challenge_method"],["S256"])
        self.assertNotIn("session",url)
        self.assertNotIn(os.environ["MP_CLIENT_SECRET"],url)
        return cookie,params["state"][0],"sample-code",self.now

    def test_proof_replay_session_and_duplicate(self):
        proof=self.begin(self.owner)
        self.assertRaises(mp.Unavailable,w.callback,self.db,proof[0],"z"*43,*proof[2:])
        w.callback(self.db,*proof)
        self.assertRaises(mp.Unavailable,w.callback,self.db,*proof)
        self.assertRaises(mp.Unavailable,w.change,self.db,self.owner,"other","confirm",self.now)
        self.assertNotIn(self.token,str(self.db.data))
        self.assertEqual(w.status(self.db,self.owner,"session",self.now)["pending"],"3456")
        w.change(self.db,self.owner,"session","confirm",self.now)
        self.assertEqual(w.credentials(self.db,self.owner),("123456",self.token))
        other="b"*32
        self.assertRaises(mp.Unavailable,w.callback,self.db,*self.begin(other))
        self.assertRaises(mp.Unavailable,merchants.merchant,self.owner,os.environ,self.db)
        os.environ["IVEPLAY_MP_RESELLER_CHECKOUT"]="yes"
        self.assertEqual(merchants.merchant(self.owner,os.environ,self.db),"123456")
        self.assertRaises(mp.Unavailable,merchants.authorized_api,self.owner,"555",mp.api,self.db)
        self.db.pending=[True]
        self.assertRaises(mp.Unavailable,w.change,self.db,self.owner,"session","disconnect",self.now)
        self.db.pending=[]
        w.change(self.db,self.owner,"session","disconnect",self.now)
        self.assertFalse(w.status(self.db,self.owner,"session",self.now)["connected"])
        self.assertNotIn(w.reverse(self.db,"123456"),self.db.data)

    def test_no_setup_no_silent_fallback(self):
        self.assertRaises(mp.Unavailable,w.start,self.db,"founder","session",self.now)
        self.assertRaises(mp.Unavailable,w.validate_uid,"555")
        os.environ.pop("MP_CLIENT_SECRET")
        self.assertFalse(w.status(self.db,self.owner,"session",self.now)["available"])
        self.assertRaises(mp.Unavailable,self.begin,self.owner)

    def test_expired_and_replaced_attempt(self):
        old=self.begin(self.owner)
        new=self.begin(self.owner)
        self.assertRaises(mp.Unavailable,w.callback,self.db,*old)
        self.assertRaises(mp.Unavailable,w.callback,self.db,*new[:3],self.now+601)

    def test_authorization_required(self):
        from flask import Flask
        app=Flask(__name__)
        app.add_url_rule("/legacy-wallet","wallet",lambda:"ok")
        w.register(app,MagicMock())
        app.register_error_handler(w.auth.AuthError,lambda e:("",403))
        http=app.test_client()
        self.assertEqual(http.get(w.BASE).status_code,403)
        self.assertEqual(http.post(w.BASE,json={"action":"disconnect"}).status_code,403)
        self.assertIn("Não foi possível",http.get("/oauth/mercadopago/callback").get_data(as_text=True))


class SellerRegistration(unittest.TestCase):
    def setUp(self):
        from test_founder_sale_inbox import DB
        from commercial_resellers import identity
        from flask import Flask
        class Store(DB):
            def close(self):
                pass
            def set(self,doc,row,merge=False):
                if merge:
                    row=dict(self.data.get(doc.path,{}),**row)
                self.data[doc.path]=row
            def create(self,doc,row):
                if doc.path in self.data:
                    raise AssertionError("overwrite")
                self.data[doc.path]=row
        self.ident="b"*32
        expiry=int(time.time())+86400
        self.actor=dict(id=self.ident,role="chef_master",mode="monthly",created_at=1234,
                        parent_id="panel",expires_at=expiry,status="active")
        self.private=Store({"/system/super_admin":dict(account_id="panel"),
            "/credit_wallets/"+self.ident:dict(account_id=self.ident,balance=5,unlimited_until=expiry)})
        self.db=Store({"/system/super_admin":dict(account_id="root"),
            "/accounts/root":dict(id="root",source="commercial_bootstrap_v1",status="active",role="super_admin"),
            "/system/commercial_guard":dict(purpose="iveplay-commercial",project="demo",database="db",synthetic_data_only=False)})
        for mock in [
            patch.dict(os.environ,dict(IVEPLAY_INBOX_PANEL_FOUNDER_ID="panel",
                IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="root",IVEPLAY_FOUNDER_SALE_INBOX="yes"),clear=True),
            patch.object(w,"commercial",return_value=self.db),
            patch.object(w,"configured",return_value=True),
            patch.object(w.auth,"session_actor",return_value=(self.ident,self.actor)),
            patch.object(w,"run",side_effect=lambda db,fn:fn(db)),
            patch("mac_commercial_preflight.verify_commercial_configuration",return_value=("demo","db"))]:
            mock.start()
            self.addCleanup(mock.stop)
        self.key=identity(self.ident,self.actor)
        app=Flask(__name__)
        w.register(app,self.private)
        self.http=app.test_client()
        self.headers={"Authorization":"Bearer offline"}

    def test_explicit_connect_only(self):
        before=dict(self.db.data)
        result=self.http.get(w.BASE,headers=self.headers)
        self.assertTrue(result.json["needs_registration"])
        self.assertEqual(self.db.data,before)
        with patch.object(w,"start",return_value=("https://example.invalid","dummy")):
            for _ in range(2):
                self.assertEqual(self.http.post(w.BASE,headers=self.headers,json={"action":"connect"}).status_code,200)
        self.assertEqual(len(self.db.data),len(before)+3)
        self.assertEqual(self.db.data["/credit_wallets/"+self.key]["balance"],0)
        self.assertEqual(self.private.data["/credit_wallets/"+self.ident]["balance"],5)
        self.assertNotIn("needs_registration",self.http.get(w.BASE,headers=self.headers).json)

    def test_no_overwrite_or_orphan_reuse(self):
        for name in ["accounts","credit_wallets","commercial_wallets","mp_seller_links"]:
            with patch.dict(self.db.data,{"/"+name+"/"+self.key:dict(existing=True)}):
                before=dict(self.db.data)
                result=self.http.post(w.BASE,headers=self.headers,json={"action":"connect"})
                self.assertEqual(result.json["error"],"registration_conflict")
                self.assertEqual(self.db.data,before)

    def test_no_provision_without_approval(self):
        for payload in [dict(action="confirm"),dict(action="disconnect"),dict(action="connect",owner=self.key)]:
            self.assertEqual(self.http.post(w.BASE,headers=self.headers,json=payload).status_code,409)
        with patch.object(w,"configured",return_value=False):
            self.assertEqual(self.http.post(w.BASE,headers=self.headers,json={"action":"connect"}).status_code,409)
        with patch.dict(self.actor,status="blocked"):
            self.assertEqual(self.http.post(w.BASE,headers=self.headers,json={"action":"connect"}).status_code,403)
        self.assertNotIn("/accounts/"+self.key,self.db.data)

    def test_each_level_connects_its_own_account_and_rejects_cross_payments(self):
        from commercial_resellers import identity,owner_valid
        from founder_sale_inbox import panel_binding
        from types import SimpleNamespace
        self.enterContext(patch.dict(os.environ,dict(
            MP_CLIENT_ID="123456",MP_CLIENT_SECRET="dummy-client-secret",
            MP_WALLET_KEY=Fernet.generate_key().decode(),MP_PRODUCTION_SELLER_ID="555",
            MP_PRODUCTION_ACCESS_TOKEN="APP_USR-fake",MP_PRODUCTION_WEBHOOK_SECRET="fake-webhook-only",
            IVEPLAY_MP_FOUNDER_CHECKOUT="yes",IVEPLAY_MP_RESELLER_CHECKOUT="yes")))
        self.private.data["/accounts/panel"]=dict(id="panel",role="super_admin",status="active")
        parent="panel"
        links=[]
        for i,role in enumerate(("chef_master","ultra_master","master_revenda"),1):
            ident=str(i)*32
            actor=dict(self.actor,id=ident,role=role,parent_id=parent,email_verified=True)
            self.private.data["/accounts/"+ident]=actor
            self.private.data["/credit_wallets/"+ident]=dict(account_id=ident,balance=5,unlimited_until=actor["expires_at"])
            uid=str(9000+i)
            fake="APP_USR-fake-"+uid
            with patch.object(w.auth,"session_actor",return_value=(ident,actor)):
                owner=panel_binding(self.private,None,ident,actor)
                self.assertTrue(owner)
                if i>1:
                    self.assertIsNone(identity(ident,actor))
                self.assertTrue(self.http.get(w.BASE,headers=self.headers).json["needs_registration"])
                start=self.http.post(w.BASE,headers=self.headers,json={"action":"connect"})
                self.assertEqual(start.status_code,200)
                state=parse_qs(urlsplit(start.json["url"]).query)["state"][0]
                proof=start.headers["Set-Cookie"].split(";",1)[0].split("=",1)[1]
                with patch.object(w,"exchange",return_value=(uid,fake,3600)):
                    w.callback(self.db,proof,state,"dummy-code",int(time.time()))
                result=self.http.post(w.BASE,headers=self.headers,json={"action":"confirm"})
                self.assertEqual(result.status_code,200)
                view=self.http.get(w.BASE,headers=self.headers).json
                self.assertTrue(view["connected"] and view["sales"])
                self.assertEqual(view["suffix"],uid)
                self.assertNotIn(fake,str(view))
                self.assertTrue(owner_valid(self.db,owner))
                self.assertEqual(self.private.data["/credit_wallets/"+ident]["balance"],5)
                links.append((owner,uid,fake))
            parent=ident
        self.assertEqual(len({owner for owner,_,_ in links}),3)
        repo=SimpleNamespace(client=self.db)
        for owner,uid,fake in links:
            merchants.check_owner(repo,None,owner,uid)
            self.assertEqual(merchants.merchant(owner,os.environ,self.db),uid)
            call=merchants.authorized_api(owner,uid,mp.api,self.db)
            self.assertEqual(call.keywords["delegated"],fake)
            for other in ["555"]+[item[1] for item in links if item[1]!=uid]:
                with self.assertRaises(mp.Unavailable):
                    merchants.authorized_api(owner,other,mp.api,self.db)
                with self.assertRaises(mp.Unavailable):
                    merchants.check_owner(repo,None,owner,other)
        with patch.dict(self.private.data["/accounts/"+"2"*32],status="blocked"):
            self.assertIsNone(panel_binding(self.private,None,ident,actor))
        with patch.dict(self.private.data["/accounts/"+"1"*32],expires_at=1):
            self.assertIsNone(panel_binding(self.private,None,ident,actor))
        with patch.dict(self.private.data["/system/super_admin"],account_id="wrong"):
            self.assertIsNone(panel_binding(self.private,None,ident,actor))
        with patch.dict(self.db.data["/accounts/"+owner],panel_parent_id="9"*32):
            self.assertFalse(owner_valid(self.db,owner))
