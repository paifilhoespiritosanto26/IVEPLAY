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
