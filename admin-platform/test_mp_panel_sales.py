"""Isolated tests. No HTTP transport or live credentials."""
import os
import unittest
import uuid
from unittest.mock import patch
from google.cloud import firestore

import mp_panel_sales as sales
import mp_orders as mp
import firestore_auth as auth
from resale_prices import MONTHLY


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"Requires Firestore emulator")
class PanelPixTests(unittest.TestCase):
    def setUp(self):
        self.db=firestore.Client(project="demo-pp-"+uuid.uuid4().hex[:10])
        self.addCleanup(self.db.close)
        self.password="Fake-Pass-Test-123"
        self.root=auth.bootstrap(self.db,"founder",self.password)
        self.session=auth.login(self.db,"founder",self.password)["token"]
        from cryptography.fernet import Fernet
        self.enterContext(patch.dict(os.environ,IVEPLAY_FOUNDER_SALE_INBOX="yes",MP_WALLET_KEY=Fernet.generate_key().decode(),
            IVEPLAY_INBOX_PANEL_FOUNDER_ID=self.root,IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="c"*32))
        self.enterContext(patch.object(sales,"merchant_api",return_value=("12345",self.provider)))
        self.enterContext(patch.object(mp,"api",side_effect=AssertionError("network")))
        self.posts=0
        self.order={}
        self.oid="ORD"+"B"*24
        self.buyer=dict(full_name="Nome Teste",email="teste@example.invalid",whatsapp="11999999999",
                        username="comprador",password=self.password,confirm_password=self.password)

    def provider(self,path,payload=None,key=None):
        if payload is not None:
            self.assertEqual(path,"/v1/orders")
            self.assertEqual(str(uuid.UUID(key)),key)
            self.assertNotIn("password",str(payload))
            self.posts+=1
            self.order=dict(payload,id=self.oid,status="action_required",status_detail="waiting_transfer",
                            user_id="12345",currency="BRL",live_mode=True)
            p=self.order["transactions"]["payments"][0]
            p.update(status="action_required",status_detail="waiting_transfer")
            p["payment_method"]["qr_code"]="000201br.gov.bcb.pix"+"0"*30
        else:
            self.assertEqual(path,"/v1/orders/"+self.oid)
        return self.order

    def start(self,role="master_revenda",session=None,seller=None):
        token=sales.invite(self.db,session or self.session,role)["invite"]
        self.req=dict(action="status",invite=token,secret="a"*64)
        self.assertEqual(sales.checkout(self.db,self.req)["price_cents"],MONTHLY[role])
        self.start_req=dict(self.req,action="start",confirm="PIX_PANEL_30_DAYS",buyer=self.buyer)
        out=sales.checkout(self.db,self.start_req)
        self.assertEqual(out["status"],"pending")
        self.assertIn("pix_code",out)
        self.assertEqual(self.posts,1)

    def pay(self):
        amount=self.order["total_amount"]
        self.order.update(status="processed",status_detail="accredited",total_paid_amount=amount)
        self.order["transactions"]["payments"][0].update(status="processed",status_detail="accredited",
                                                          paid_amount=amount,id="PAY"+"C"*24)

    def test_activate_once_by_notice_and_recover_in_browser(self):
        self.start("chef_master")
        self.assertEqual(self.order["total_amount"],"150.00")
        self.assertEqual(sales.checkout(self.db,self.start_req)["status"],"pending")
        self.assertEqual(self.posts,1)
        with self.assertRaises(auth.AuthError):
            auth.login(self.db,"comprador",self.password)
        with self.assertRaises(mp.Unavailable):
            sales.checkout(self.db,dict(self.req,secret="f"*64))
        self.pay()
        for _ in range(2):
            self.assertEqual(sales.notification(self.db,self.oid,"12345"),"active")
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")
        auth.login(self.db,"comprador",self.password)
        rows=[x.to_dict() for x in self.db.collection("accounts").stream()]
        self.assertEqual(len(rows),2)
        buyer=next(r for r in rows if r["username"]=="comprador")
        self.assertEqual(buyer["parent_id"],self.root)
        self.assertEqual(buyer["role"],"chef_master")
        self.assertFalse(buyer["email_verified"])
        self.assertEqual(buyer["expires_at"]-buyer["created_at"],2592000)
        self.assertEqual(sales.read(auth.ref(self.db,"credit_wallets",buyer["id"]))["balance"],0)
        self.assertNotIn("account",sales.read(auth.ref(self.db,sales.SALES,auth.digest(self.req["invite"]))))

    def test_bad_evidence_does_not_activate(self):
        self.start("ultra_master")
        self.assertEqual(self.order["total_amount"],"100.00")
        self.pay()
        for key,bad in (("user_id","666"),("external_reference","wrong"),("total_amount","50.00"),
                        ("currency","USD"),("total_paid_amount","0.00"),("live_mode",False)):
            with patch.dict(self.order,{key:bad}),self.assertRaises(mp.Unavailable):
                sales.checkout(self.db,self.req)
        with self.assertRaises(mp.Unavailable):
            sales.notification(self.db,self.oid,"678")
        self.assertEqual(len(list(self.db.collection("accounts").stream())),1)
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")

    def test_expired_without_payment_releases_registration(self):
        self.start()
        self.assertEqual(self.order["total_amount"],"50.00")
        self.order.update(status="expired",total_paid_amount="0.00")
        self.order["transactions"]["payments"][0].update(status="expired")
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"closed")
        self.assertFalse(auth.ref(self.db,"usernames",auth.username_key("comprador")).get().exists)
        self.assertFalse(auth.ref(self.db,"account_emails",auth.digest(self.buyer["email"])).get().exists)

    def test_seller_and_offer_are_not_client_controlled(self):
        seller=auth.create_panel(self.db,self.session,"seller",self.password,"ultra_master",90)["id"]
        session=auth.login(self.db,"seller",self.password)["token"]
        with self.assertRaises(mp.Unavailable):
            sales.invite(self.db,session,"chef_master")
        self.start(session=session,seller=seller)
        self.pay()
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")
        row=next(r.to_dict() for r in self.db.collection("accounts").stream() if r.get("username")=="comprador")
        self.assertEqual(row["parent_id"],seller)

    def test_invite_recovery_does_not_duplicate_or_reopen(self):
        first=sales.invite(self.db,self.session,"master_revenda")
        second=sales.invite(self.db,self.session,"master_revenda",resume=True)
        self.assertEqual(first["invite"],second["invite"])
        self.assertEqual(self.posts,0)
        self.start()
        self.assertNotEqual(first["invite"],self.req["invite"])
        with self.assertRaises(mp.Unavailable):
            sales.invite(self.db,self.session,"master_revenda",resume=True)
        self.assertEqual(self.posts,1)

    def test_no_browser_or_webhook_after_payment(self):
        self.start()
        self.pay()
        doc=auth.ref(self.db,sales.SALES,auth.digest(self.req["invite"]))
        now=sales.read(doc)["next_check"]
        self.assertIsNone(sales.recover(self.db,doc,now-1))
        self.assertEqual(sales.recover(self.db,doc,now),"active")
        self.assertIsNone(sales.recover(self.db,doc,now+500))
        self.assertEqual(self.posts,1)
        auth.login(self.db,"comprador",self.password)

    def test_real_endpoint_requires_same_origin_and_session(self):
        from flask import Flask
        app=Flask(__name__)
        with patch.object(sales,"enabled",return_value=True):
            sales.register(app,self.db)
            app.extensions.update(panel_pix_monitor=True,iveplay_commercial_checkout=True)
            http=app.test_client()
            path="/api/panel-pix"
            headers={"Origin":"https://localhost","Authorization":"Bearer "+self.session}
            data=dict(action="invite",role="ultra_master")
            self.assertEqual(http.post(path,json=data).status_code,403)
            self.assertEqual(http.post(path,json=data,headers={"Origin":"https://localhost"}).status_code,409)
            self.assertEqual(http.post(path,json=dict(data,price=1),headers=headers).status_code,409)
            token=http.post(path,json=data,headers=headers).json["invite"]
            req=dict(action="status",invite=token,secret="c"*64)
            self.assertEqual(http.post(path,json=req,headers=headers).json["price_cents"],10000)
            self.assertEqual(self.posts,0)

    def test_deferred_runtime_preserves_panel_webhook_and_recovery(self):
        from flask import Flask
        import commercial_inbox_scheduler as scheduler
        app=Flask(__name__)
        def notify(*args):
            return False
        calls=[]
        app.extensions.update(panel_pix_notice=notify,panel_pix_start=lambda:calls.append("start"))
        def attach(target):
            target.extensions["iveplay_commercial_scheduler"]=object()
            return True
        def mount(target):
            self.assertIs(target.extensions["panel_pix_notice"],notify)
            target.extensions["panel_pix_start"]()
            target.extensions["iveplay_commercial_checkout"]=object()
            return True
        with patch.object(scheduler,"enabled",return_value=True),patch.object(scheduler,"attach_commercial_runtime",side_effect=attach),patch.dict(os.environ,IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED="yes"),patch("commercial_checkout_mount.attach_commercial_checkout",side_effect=mount):
            self.assertTrue(scheduler.defer_commercial_runtime(app))
            http=app.test_client()
            http.get("/")
            http.get("/")
            self.assertIn("iveplay_commercial_checkout",app.extensions)
            self.assertEqual(calls,["start"])
