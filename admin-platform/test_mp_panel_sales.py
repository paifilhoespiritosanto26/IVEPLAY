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
        self.enterContext(patch.dict(os.environ,IVEPLAY_FOUNDER_SALE_INBOX="yes",
            IVEPLAY_INBOX_PANEL_FOUNDER_ID=self.root,IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="c"*32))
        self.enterContext(patch.object(sales,"merchant_api",return_value=("12345",self.provider)))
        self.enterContext(patch.object(mp,"api",side_effect=AssertionError("network")))
        self.posts=0
        self.order={}
        self.oid="ORD"+"B"*24
        self.buyer=dict(full_name="Nome Teste",email="teste@example.invalid",whatsapp="11999999999",
                        username="comprador",password=self.password,confirm_password=self.password)

    def offer(self,role="master_revenda",seller=None):
        oid=uuid.uuid4().hex
        auth.ref(self.db,"hosted_panel_offer_previews",oid).create(dict(seller_id=seller or self.root,
            active=True,role=role,mode="monthly",days=30,price_cents=MONTHLY[role]))
        return oid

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
        token=sales.invite(self.db,session or self.session,self.offer(role,seller))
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
        with self.assertRaises(mp.Unavailable):
            sales.invite(self.db,self.session,self.offer(seller=seller))
        session=auth.login(self.db,"seller",self.password)["token"]
        with self.assertRaises(mp.Unavailable):
            sales.invite(self.db,session,self.offer("chef_master",seller))
        self.start(session=session,seller=seller)
        self.pay()
        self.assertEqual(sales.checkout(self.db,self.req)["status"],"active")
        row=next(r.to_dict() for r in self.db.collection("accounts").stream() if r.get("username")=="comprador")
        self.assertEqual(row["parent_id"],seller)
