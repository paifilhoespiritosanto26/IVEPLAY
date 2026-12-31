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

    def proof(self):
        import panel_enrollment as enroll
        import time
        scope=enroll.purchase(auth.digest(self.req["invite"]),self.req["secret"])
        doc=enroll.ticket(self.db,scope,self.buyer["username"],self.buyer["email"])
        doc.set(dict(verified=True,expires=int(time.time())+600))
        return doc

    def test_purchase_requires_verified_address_before_reserving_credits(self):
        import panel_enrollment as enroll
        from flask import Flask
        self.choice()
        self.proof().delete()
        with self.assertRaises(auth.AuthError):
            self.choose("master_revenda","credits",3,750)
        self.assertEqual(self.posts,0)
        app=Flask(__name__)
        app.extensions["panel_pix_notice"]=True
        enroll.register(app,self.db)
        http=app.test_client()
        def post(**data):
            return http.post("/api/panel-enrollment",json=data,headers={"Origin":enroll.ORIGIN})
        with patch.object(enroll.mail,"ready",return_value=True),patch.object(enroll.mail,"deliver") as send,patch.object(sales,"enabled",return_value=True):
            out=post(**dict(self.req,action="purchase",email=self.buyer["email"],username=self.buyer["username"]))
            self.assertEqual(out.status_code,200)
            key=out.json["ticket"]
            code=send.call_args.args[1]
            self.assertEqual(post(action="confirm",ticket=key,code=code).status_code,200)
            self.assertEqual(post(action="confirm",ticket=key,code=code).status_code,400)
            with patch.dict(self.buyer,email="other@example.invalid"),self.assertRaises(auth.AuthError):
                self.choose("master_revenda","credits",3,750)
            self.assertEqual(self.posts,0)
            self.choose("master_revenda","credits",3,750)
            self.assertFalse(auth.ref(self.db,"panel_email_enrollments",key).get().exists)

    def test_manual_confirmation_and_external_reset(self):
        from firestore_api_pilot import create_app
        import panel_enrollment as enroll
        app=create_app(self.db)
        enroll.register(app,self.db)
        enroll.mail.register(app,self.db)
        http=app.test_client()
        def post(path,data,session=True):
            headers={"Origin":enroll.ORIGIN}
            if session:
                headers["Authorization"]="Bearer "+self.session
            return http.post("/api/"+path,json=data,headers=headers)
        details=dict(username="direct",email="owner@example.invalid",role="chef_master")
        data=dict(details,password=self.password,mode="credits",days=None,initial_credits=2)
        with patch.object(enroll.mail,"ready",return_value=True),patch.object(enroll.mail,"deliver") as send:
            self.assertEqual(post("panels",data).status_code,403)
            self.assertEqual(post("panel-enrollment",dict(details,action="manual")).json,{"ok":True})
            key=send.call_args.kwargs["manual_link"].split("#confirmar=")[1]
            code=send.call_args.args[1]
            self.assertEqual(post("panels",data).status_code,403)
            self.assertEqual(post("panel-enrollment",dict(action="confirm",ticket=key,code=code),False).status_code,200)
            self.assertEqual(post("panels",dict(data,username="other")).status_code,403)
            result=post("panels",data)
            self.assertEqual(result.status_code,201)
            user=sales.read(auth.ref(self.db,"accounts",result.json["id"]))
            self.assertTrue(user["email_verified"])
            send.reset_mock()
            self.assertEqual(post("founder/email-recovery",dict(purpose="reset",email=details["email"]),False).status_code,200)
            self.assertEqual(send.call_args.args[2],"reset")

    def start(self,role="master_revenda",session=None,seller=None):
        token=sales.invite(self.db,session or self.session,role)["invite"]
        self.req=dict(action="status",invite=token,secret="a"*64)
        self.assertEqual(sales.checkout(self.db,self.req)["price_cents"],MONTHLY[role])
        self.start_req=dict(self.req,action="start",confirm="PIX_PANEL_30_DAYS",buyer=self.buyer)
        self.proof()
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
        self.assertTrue(buyer["email_verified"])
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
            for unit in (0,-1,None,True,"300",250.5,100000001):
                self.assertEqual(http.post(path,json=dict(action="invite",role="choice",unit=unit),headers=headers).status_code,409)
            custom=http.post(path,json=dict(action="invite",role="choice",unit=325),headers=headers)
            self.assertEqual(custom.json["unit"],325)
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

    def choice(self,session=None,unit=None):
        token=sales.invite(self.db,session or self.session,"choice",unit=unit)["invite"]
        self.req=dict(action="status",invite=token,secret="b"*64)
        self.proof()
        return sales.checkout(self.db,self.req)

    def choose(self,role,mode,n,total):
        return sales.checkout(self.db,dict(self.req,action="start",confirm="PIX_PANEL_CHOICE",
              buyer=self.buyer,selection=dict(role=role,mode=mode,quantity=n,total=total)))

    def buyer_account(self):
        uid=sales.read(auth.ref(self.db,"usernames",auth.username_key("comprador")))["account_id"]
        return sales.read(auth.ref(self.db,"accounts",uid)),sales.read(auth.ref(self.db,"credit_wallets",uid))

    def test_open_invitation_credit_delivery_once(self):
        menu=self.choice()
        self.assertEqual(menu["unit"],250)
        self.assertEqual([x["monthly"] for x in menu["plans"]],[5000,10000,15000])
        self.assertEqual(self.posts,0)
        for n,total in [(True,200),(0,0),(-1,-200),(1.5,300),(1000001,200000200),(12,200)]:
            with self.assertRaises(ValueError):
                self.choose("chef_master","credits",n,total)
        self.assertEqual(self.posts,0)
        out=self.choose("chef_master","credits",12,3000)
        self.assertEqual(out["status"],"pending")
        self.assertEqual(self.order["total_amount"],"30.00")
        self.assertEqual(self.order["transactions"]["payments"][0]["amount"],"30.00")
        self.assertFalse(self.buyer_account()[0])
        self.pay()
        self.assertEqual(sales.notification(self.db,self.oid,"12345"),"active")
        self.assertEqual(sales.checkout(self.db,self.req)["quantity"],12)
        self.assertEqual(self.posts,1)
        user,wallet=self.buyer_account()
        self.assertEqual(user["role"],"chef_master")
        self.assertIsNone(user["expires_at"])
        self.assertEqual(wallet["balance"],12)
        self.assertIsNone(wallet["unlimited_until"])
        self.assertFalse(sales.has_intrinsic_unlimited_credits(user["role"],user))
        token=auth.login(self.db,"comprador",self.password)["token"]
        with self.assertRaises(auth.AuthError):
            auth.create_panel(self.db,token,"customer",self.password,"master_revenda",None,
                              mode="credits",initial_credits=13)
        self.assertEqual(len(list(self.db.collection("credit_events").stream())),1)

    def test_master_monthly_50_webhook_and_reset_before_first_login(self):
        import panel_enrollment as enroll
        from firestore_api_pilot import create_app
        app=create_app(self.db)
        enroll.register(app,self.db)
        enroll.mail.register(app,self.db)
        http=app.test_client()
        headers={"Origin":enroll.ORIGIN}
        def post(path,**body):
            return http.post("/api/"+path,base_url=enroll.ORIGIN,headers=headers,json=body)

        with patch.object(enroll.mail,"ready",return_value=True), \
             patch.object(enroll.mail,"deliver") as send, \
             patch.object(sales,"enabled",return_value=True):
            sales.register(app,self.db)
            app.extensions.update(panel_pix_monitor=True,iveplay_commercial_checkout=True)
            token=sales.invite(self.db,self.session,"choice",unit=250)["invite"]
            req=dict(invite=token,secret="c"*64)
            email=self.buyer["email"]
            name=self.buyer["username"]
            start=dict(req,action="start",confirm="PIX_PANEL_CHOICE",buyer=self.buyer,
                       selection=dict(role="master_revenda",mode="monthly",quantity=0,total=5000))
            self.assertEqual(post("panel-pix",**start).status_code,409)
            self.assertEqual(self.posts,0)
            ticket=post("panel-enrollment",**req,action="purchase",email=email,username=name)
            self.assertEqual(ticket.status_code,200)
            address,code,purpose=send.call_args.args
            self.assertEqual((address,purpose),(email,"enrollment"))
            self.assertRegex(code,"^[0-9]{6}$")
            self.assertEqual(post("panel-enrollment",action="confirm",
                                  ticket=ticket.json["ticket"],code=code).status_code,200)
            for _ in range(2):
                self.assertEqual(post("panel-pix",**start).json["status"],"pending")
            self.assertEqual(self.order["total_amount"],"50.00")
            self.assertEqual(self.posts,1)
            send.reset_mock()
            def recover(**extra):
                return post("founder/email-recovery",purpose="reset",email=email,**extra)
            self.assertEqual(recover().status_code,200)
            send.assert_not_called()
            self.pay()
            for _ in range(2):
                self.assertEqual(sales.notification(self.db,self.oid,"12345"),"active")
            self.assertEqual(len(list(self.db.collection("mp_panel_payments").stream())),1)
            user,wallet=self.buyer_account()
            self.assertEqual(user["role"],"master_revenda")
            self.assertEqual(user["expires_at"]-user["created_at"],30*86400)
            self.assertEqual(wallet["unlimited_until"],user["expires_at"])
            self.assertTrue(user["email_verified"])
            self.assertEqual(recover().status_code,200)
            self.assertEqual(send.call_count,1)
            address,code,purpose=send.call_args.args
            self.assertEqual((address,purpose),(email,"reset"))
            self.assertRegex(code,"^[0-9]{6}$")
            new="Demo!888"
            self.assertEqual(recover(code=code,password=new).status_code,200)
            self.assertEqual(recover(code=code,password=new).status_code,400)
            with self.assertRaises(auth.AuthError):
                auth.login(self.db,name,self.password)
            self.assertTrue(auth.login(self.db,name,new)["token"])
            self.assertEqual(self.posts,1)

    def test_open_invitation_monthly(self):
        self.choice()
        with self.assertRaises(ValueError):
            self.choose("master_revenda","monthly",1,5000)
        self.choose("master_revenda","monthly",0,5000)
        self.pay()
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")
        user,wallet=self.buyer_account()
        self.assertEqual(user["expires_at"]-user["created_at"],30*86400)
        self.assertEqual(wallet["unlimited_until"],user["expires_at"])
        self.assertEqual(wallet["balance"],0)

    def reseller(self):
        seller=auth.create_panel(self.db,self.session,"reseller",self.password,"ultra_master",None,
                                  mode="credits",initial_credits=20)["id"]
        token=auth.login(self.db,"reseller",self.password)["token"]
        with self.assertRaises(ValueError):
            sales.invite(self.db,token,"choice",unit=0)
        self.assertEqual(self.choice(token,unit=1)["unit"],1)
        menu=self.choice(token)
        self.assertEqual(menu["unit"],250)
        self.assertEqual(menu["plans"],[dict(role="master_revenda",monthly=None,credits=True)])
        self.assertEqual(menu["max"],10)
        for role,mode,n,cents in [("ultra_master","credits",1,250),("master_revenda","credits",11,2750),
                                   ("master_revenda","monthly",0,5000)]:
            with self.assertRaises(ValueError):
                self.choose(role,mode,n,cents)
        self.assertEqual(self.posts,0)
        self.choose("master_revenda","credits",3,750)
        self.assertEqual(self.order["total_amount"],"7.50")
        wallet=auth.ref(self.db,"credit_wallets",seller)
        self.assertEqual(sales.read(wallet)["balance"],17)
        return wallet

    def test_limited_reseller_expiration_returns_reservation_once(self):
        wallet=self.reseller()
        self.order.update(status="expired",total_paid_amount="0.00")
        self.order["transactions"]["payments"][0].update(status="expired")
        for _ in range(2):
            self.assertEqual(sales.checkout(self.db,self.req)["status"],"closed")
            self.assertEqual(sales.read(wallet)["balance"],20)

    def test_limited_reseller_credit_purchase(self):
        wallet=self.reseller()
        self.pay()
        self.assertEqual(sales.notification(self.db,self.oid,"12345"),"active")
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")
        self.assertEqual(sales.read(wallet)["balance"],17)
        self.assertEqual(self.buyer_account()[1]["balance"],3)

    def test_chef_50_credits_retains_10_even_with_two_open_links(self):
        seller=auth.create_panel(self.db,self.session,"chef",self.password,"chef_master",None,
                                  mode="credits",initial_credits=50)["id"]
        token=auth.login(self.db,"chef",self.password)["token"]
        menu=self.choice(token)
        self.assertTrue(menu["limited"])
        self.assertEqual(menu["max"],40)
        self.assertTrue(all(not p["monthly"] for p in menu["plans"]))
        other=self.req.copy()
        self.choice(token)
        with self.assertRaises(sales.StockUnavailable):
            self.choose("master_revenda","credits",41,10250)
        self.assertEqual(self.posts,0)
        self.choose("master_revenda","credits",40,10000)
        self.assertEqual(self.order["total_amount"],"100.00")
        wallet=auth.ref(self.db,"credit_wallets",seller)
        self.assertEqual(sales.read(wallet)["balance"],10)
        with self.assertRaises(sales.StockUnavailable):
            sales.checkout(self.db,other)
        with self.assertRaises(sales.StockUnavailable):
            sales.invite(self.db,token,"choice")
        self.assertEqual(self.posts,1)
        self.pay()
        sales.notification(self.db,self.oid,"12345")
        self.assertEqual(sales.read(wallet)["balance"],10)
        self.assertEqual(self.buyer_account()[1]["balance"],40)
        wallet.update({"balance":15})
        self.assertEqual(sales.checkout(self.db,other)["max"],5)

    def test_subscriber_with_zero_balance_can_sell_credits(self):
        seller=auth.create_panel(self.db,self.session,"monthly",self.password,"ultra_master",90)["id"]
        token=auth.login(self.db,"monthly",self.password)["token"]
        menu=self.choice(token)
        self.assertFalse(menu["limited"])
        self.assertEqual(menu["plans"][0]["monthly"],5000)
        self.choose("master_revenda","credits",200,50000)
        self.pay()
        sales.notification(self.db,self.oid,"12345")
        self.assertEqual(sales.read(auth.ref(self.db,"credit_wallets",seller))["balance"],0)
        self.assertEqual(self.buyer_account()[1]["balance"],200)

    def test_per_invite_price_is_immutable_and_buyer_cannot_override(self):
        self.assertEqual(self.choice(unit=300)["unit"],300)
        first=self.req.copy()
        self.assertEqual(self.choice(unit=425)["unit"],425)
        self.assertEqual(sales.invite(self.db,self.session,"choice",resume=True)["unit"],425)
        self.req=first
        self.assertEqual(sales.checkout(self.db,first)["unit"],300)
        with self.assertRaises(ValueError):
            self.choose("master_revenda","credits",40,10000)
        with self.assertRaises(ValueError):
            sales.checkout(self.db,dict(first,action="start",confirm="PIX_PANEL_CHOICE",buyer=self.buyer,
                  selection=dict(role="master_revenda",mode="credits",quantity=40,total=10000,unit=250)))
        self.assertEqual(self.posts,0)
        self.choose("master_revenda","credits",40,12000)
        self.assertEqual(self.order["total_amount"],"120.00")
        self.pay()
        self.assertEqual(sales.checkout(self.db,first)["status"],"active")
        self.assertEqual(self.buyer_account()[1]["balance"],40)

    def test_two_reais_and_centavo_invitations(self):
        self.assertEqual(self.choice(unit=1)["unit"],1)
        self.assertEqual(self.choice(unit=200)["unit"],200)
        self.assertEqual(sales.invite(self.db,self.session,"choice",resume=True)["unit"],200)
        self.choose("master_revenda","credits",40,8000)
        self.assertEqual(self.order["total_amount"],"80.00")
        self.assertEqual(self.order["transactions"]["payments"][0]["amount"],"80.00")
        self.pay()
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")
        self.assertEqual(self.buyer_account()[1]["balance"],40)

    def test_monthly_seller_promotes_credits_at_one_real(self):
        seller=auth.create_panel(self.db,self.session,"promo",self.password,"ultra_master",90)["id"]
        token=auth.login(self.db,"promo",self.password)["token"]
        wallet=auth.ref(self.db,"credit_wallets",seller)
        self.assertEqual(sales.read(wallet)["balance"],0)
        menu=self.choice(token,unit=100)
        self.assertFalse(menu["limited"])
        self.assertEqual(menu["unit"],100)
        self.choose("master_revenda","credits",40,4000)
        self.assertEqual(self.order["total_amount"],"40.00")
        self.assertEqual(self.order["transactions"]["payments"][0]["amount"],"40.00")
        self.pay()
        self.assertEqual(sales.notification(self.db,self.oid,"12345"),"active")
        self.assertEqual(sales.read(wallet)["balance"],0)
        self.assertEqual(self.buyer_account()[1]["balance"],40)
