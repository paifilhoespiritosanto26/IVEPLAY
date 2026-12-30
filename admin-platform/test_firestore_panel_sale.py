import os
import unittest
import uuid
from google.cloud import firestore
from firestore_auth import bootstrap, login, create_panel, digest, username_key
from firestore_api_pilot import create_app

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class PanelSaleTests(unittest.TestCase):
    def test_purchase_stays_in_simulation(self):
        db=firestore.Client(project="demo-panel-sale-"+uuid.uuid4().hex[:8])
        self.addCleanup(db.close)
        pw="test-password-123456"
        bootstrap(db,"founder",pw)
        root=login(db,"founder",pw)["token"]
        seller=create_panel(db,root,"seller",pw,"ultra_master",365)["id"]
        create_panel(db,root,"master",pw,"master_revenda",365)
        st=login(db,"seller",pw)["token"]
        mt=login(db,"master",pw)["token"]
        api=create_app(db).test_client()
        def headers(t): return {"Authorization":"Bearer "+t}
        offers="/api/panel-sale/offers"
        payload={"role":"master_revenda","mode":"monthly","days":30,"price_cents":5000}
        self.assertEqual(api.post(offers,json=payload).status_code,403)
        self.assertEqual(api.post(offers,json=payload,headers=headers(mt)).status_code,403)
        self.assertEqual(api.post(offers,json={**payload,"role":"chef_master"},headers=headers(st)).status_code,403)
        self.assertEqual(api.post(offers,json={**payload,"price_cents":15000},headers=headers(st)).status_code,400)
        out=api.post(offers,json=payload,headers=headers(st))
        self.assertEqual(out.status_code,201)
        oid=out.json["offer_id"]
        self.assertEqual(api.get("/panel-sale/"+oid).status_code,200)
        public=api.get(offers+"/"+oid)
        self.assertEqual(public.status_code,200)
        self.assertEqual(public.json["price_cents"],5000)
        self.assertNotIn("seller_id",public.json)
        order_url="/api/panel-sale/orders"
        request={"offer_id":oid,"request_id":uuid.uuid4().hex}
        self.assertEqual(api.post(order_url,json={**request,"price_cents":1}).status_code,400)
        order=api.post(order_url,json=request)
        self.assertEqual(order.status_code,201)
        self.assertEqual(order.json["price_cents"],5000)
        self.assertEqual(api.post(order_url,json=request).json,order.json)
        order_id=order.json["order_id"]
        row=db.collection("sim_panel_sale_orders").document(order_id).get().to_dict()
        self.assertEqual(row["seller_id"],seller)
        self.assertFalse(row["payment_enabled"])
        charge_url="/api/panel-sale/charges"
        self.assertEqual(api.post(charge_url,json=request).status_code,403)
        registration={**request,"full_name":"Test Buyer","email":"buyer@example.invalid","whatsapp":"27900000000","username":"buyer","password":pw,"confirm_password":pw}
        url="/api/panel-sale/registrations"
        self.assertEqual(api.post(url,json={**registration,"status":"paid"}).status_code,400)
        self.assertEqual(api.post(url,json={**registration,"confirm_password":"wrong"}).status_code,400)
        self.assertEqual(api.post(url,json={**registration,"full_name":"X"}).status_code,400)
        self.assertEqual(api.post(url,json={**registration,"whatsapp":"123"}).status_code,400)
        self.assertEqual(api.post(url,json={**registration,"email":""}).status_code,400)
        self.assertEqual(api.post(url,json={**registration,"password":"abc12","confirm_password":"abc12"}).status_code,403)
        for field in ("full_name","whatsapp","email","username","password","confirm_password"):
            self.assertEqual(api.post(url,json={k:v for k,v in registration.items() if k!=field}).status_code,400)
            self.assertIn(api.post(url,json={**registration,field:"   "}).status_code,(400,403))
        result=api.post(url,json=registration)
        self.assertEqual(result.status_code,201)
        self.assertFalse(result.json["account_created"])
        self.assertFalse(result.json["payment_enabled"])
        self.assertEqual(api.post(url,json=registration).status_code,403)
        self.assertFalse(db.collection("usernames").document(username_key("buyer")).get().exists)
        self.assertEqual(api.post("/api/login",json={"username":"buyer","password":pw}).status_code,403)
        self.assertFalse(db.collection("sim_wallets").document(seller).get().exists)
        staged=db.collection("sim_panel_sale_registrations").document(order_id).get().to_dict()
        self.assertEqual(staged["full_name"],"Test Buyer")
        self.assertEqual(staged["whatsapp"],"27900000000")
        self.assertNotEqual(staged["password_hash"],pw)
        self.assertNotIn("password",staged)
        self.assertEqual(staged["status"],"pending_payment_simulation")
        self.assertEqual(api.post(charge_url,json={**request,"amount_cents":1}).status_code,400)
        self.assertEqual(api.post(charge_url,json={**request,"status":"paid"}).status_code,400)
        registration_ref=db.collection("sim_panel_sale_registrations").document(order_id)
        registration_ref.update({"order_id":"f"*64})
        self.assertEqual(api.post(charge_url,json=request).status_code,403)
        registration_ref.update({"order_id":order_id})
        charge=api.post(charge_url,json=request)
        self.assertEqual(charge.status_code,201)
        self.assertEqual(charge.json["amount_cents"],5000)
        self.assertEqual(charge.json["status"],"unpaid_simulation")
        self.assertFalse(charge.json["payment_enabled"])
        self.assertEqual(api.post(charge_url,json=request).json,charge.json)
        self.assertEqual(len(list(db.collection("sim_panel_sale_charges").stream())),1)
        self.assertFalse(db.collection("sim_wallets").document(seller).get().exists)
        self.assertFalse(db.collection("usernames").document(username_key("buyer")).get().exists)

        from firestore_auth import AuthError
        from firestore_panel_sale_confirmation import confirm_fixture_payment
        from firestore_panel_sale_fulfillment import fulfill_fixture_order
        from firestore_panel_sale_wallet import credit_fixture_sale
        from firestore_wallet_simulation import settle
        charge_id=charge.json["charge_id"]
        event="fixture_test_payment"
        with self.assertRaises(AuthError):
            fulfill_fixture_order(db,order_id,event)
        with self.assertRaises(AuthError):
            credit_fixture_sale(db,order_id,event)
        with self.assertRaises(AuthError):
            confirm_fixture_payment(db,charge_id,4999,"BRL",event)
        registration_ref.update({"order_id":"f"*64})
        with self.assertRaises(AuthError):
            confirm_fixture_payment(db,charge_id,5000,"BRL",event)
        registration_ref.update({"order_id":order_id})
        confirmed=confirm_fixture_payment(db,charge_id,5000,"BRL",event)
        self.assertEqual(confirmed,confirm_fixture_payment(db,charge_id,5000,"BRL",event))
        with self.assertRaises(AuthError):
            confirm_fixture_payment(db,charge_id,5000,"BRL","fixture_duplicate")
        with self.assertRaises(AuthError):
            credit_fixture_sale(db,order_id,event)
        registration_ref.update({"order_id":"f"*64})
        with self.assertRaises(AuthError):
            fulfill_fixture_order(db,order_id,event)
        registration_ref.update({"order_id":order_id})
        charge_ref=db.collection("sim_panel_sale_charges").document(charge_id)
        paid_at=charge_ref.get().to_dict()["paid_at"]
        charge_ref.update({"paid_at":paid_at-1})
        with self.assertRaises(AuthError):
            fulfill_fixture_order(db,order_id,event)
        charge_ref.update({"paid_at":paid_at})
        expiry=registration_ref.get().to_dict()["expires_at"]
        registration_ref.update({"expires_at":paid_at})
        with self.assertRaises(AuthError):
            fulfill_fixture_order(db,order_id,event)
        registration_ref.update({"expires_at":expiry})
        self.assertFalse(db.collection("usernames").document(username_key("buyer")).get().exists)
        receipt=fulfill_fixture_order(db,order_id,event)
        self.assertEqual(receipt,fulfill_fixture_order(db,order_id,event))
        account=db.collection("accounts").document(receipt["account_id"]).get().to_dict()
        self.assertEqual(account["parent_id"],seller)
        self.assertEqual(account["role"],"master_revenda")
        self.assertEqual(account["status"],"pending_email")
        self.assertEqual(api.post("/api/login",json={"username":"buyer","password":pw}).status_code,403)
        credited=credit_fixture_sale(db,order_id,event)
        self.assertEqual(credited,credit_fixture_sale(db,order_id,event))
        wallet=db.collection("sim_wallets")
        self.assertEqual(wallet.document(seller).get().to_dict(),{"available":5000,"reserved":0})
        self.assertFalse(wallet.document("founder").get().exists)
        history=api.get("/api/wallet/history",headers=headers(st)).json["entries"]
        self.assertEqual([(x["kind"],x["amount_cents"]) for x in history],[("panel_sale",5000)])
        self.assertEqual(api.get("/api/wallet/history",headers=headers(mt)).json["entries"],[])
        withdrawal=api.post("/api/wallet/withdrawals",json={"request_id":"sale-withdrawal","amount_cents":5000},headers=headers(st))
        self.assertEqual(withdrawal.status_code,200)
        self.assertEqual((withdrawal.json["gross"],withdrawal.json["net"],withdrawal.json["fee"]),(5000,4850,150))
        self.assertFalse(wallet.document("founder").get().exists)
        settle(db,seller,"sale-withdrawal",True)
        settle(db,seller,"sale-withdrawal",True)
        self.assertEqual(wallet.document(seller).get().to_dict(),{"available":0,"reserved":0})
        self.assertEqual(wallet.document("founder").get().to_dict()["available"],150)
        self.assertEqual(len(list(wallet.document("founder").collection("fee_entries").stream())),1)
        self.assertEqual(len(list(wallet.document(seller).collection("sale_entries").stream())),1)
        self.assertEqual({x["kind"] for x in api.get("/api/wallet/history",headers=headers(st)).json["entries"]},{"panel_sale","withdrawal"})
        self.assertEqual(api.get("/api/wallet/history",headers=headers(root)).json["entries"][0]["amount_cents"],150)

        from firestore_panel_sale_email import issue_fixture_verification, verify_fixture_email
        import time
        account_id=receipt["account_id"]
        verification=issue_fixture_verification(db,order_id)
        code=verification["verification_code"]
        vref=db.collection("sim_panel_sale_email_verifications").document(account_id)
        self.assertEqual(verification["delivery"],"disabled")
        self.assertEqual(vref.get().to_dict()["token_hash"],digest(code))
        with self.assertRaises(AuthError):
            issue_fixture_verification(db,order_id)
        with self.assertRaises(AuthError):
            verify_fixture_email(db,account_id,"A"*43 if code!="A"*43 else "B"*43)
        vref.update({"expires_at":int(time.time())-1})
        with self.assertRaises(AuthError):
            verify_fixture_email(db,account_id,code)
        fresh=issue_fixture_verification(db,order_id)["verification_code"]
        with self.assertRaises(AuthError):
            verify_fixture_email(db,account_id,code)
        self.assertEqual(api.post("/api/login",json={"username":"buyer","password":pw}).status_code,403)
        self.assertEqual(verify_fixture_email(db,account_id,fresh)["status"],"active_simulation")
        with self.assertRaises(AuthError):
            verify_fixture_email(db,account_id,fresh)
        self.assertNotIn("token_hash",vref.get().to_dict())
        self.assertTrue(vref.get().to_dict()["used"])
        buyer=api.post("/api/login",json={"username":"buyer","password":pw})
        self.assertEqual(buyer.status_code,200)
        self.assertEqual(buyer.json["role"],"master_revenda")
        bt=buyer.json["token"]
        self.assertEqual(api.post(offers,json=payload,headers=headers(bt)).status_code,403)
        self.assertEqual(api.get("/api/wallet",headers=headers(bt)).json["available_cents"],0)
        self.assertEqual(api.get("/api/wallet/history",headers=headers(bt)).json["entries"],[])

        # The seller can manage only their own offers and orders.
        listings=api.get(offers,headers=headers(st))
        self.assertEqual(listings.status_code,200)
        self.assertEqual([x["offer_id"] for x in listings.json["offers"]],[oid])
        self.assertEqual(api.get(offers,headers=headers(root)).json["offers"],[])
        self.assertEqual(api.get(offers,headers=headers(mt)).status_code,403)
        self.assertEqual(api.get(offers).status_code,403)
        orders=api.get(order_url,headers=headers(st))
        self.assertEqual(orders.status_code,200)
        self.assertEqual(len(orders.json["orders"]),1)
        sold=orders.json["orders"][0]
        self.assertEqual(sold["order_id"],order_id)
        self.assertEqual(sold["status"],"active_simulation")
        self.assertTrue(sold["wallet_credited"])
        self.assertEqual(sold["amount_cents"],5000)
        self.assertNotIn("seller_id",sold)
        self.assertNotIn("email",sold)
        self.assertNotIn("password_hash",sold)
        self.assertEqual(api.get(order_url,headers=headers(root)).json["orders"],[])
        self.assertEqual(api.get(order_url,headers=headers(mt)).json["orders"],[])
        self.assertEqual(api.get(order_url).status_code,403)
        deactivate=offers+"/"+oid+"/deactivate"
        for other in (root,mt,bt):
            self.assertEqual(api.post(deactivate,json={},headers=headers(other)).status_code,403)
        self.assertEqual(api.post(deactivate,json={"active":True},headers=headers(st)).status_code,400)
        self.assertEqual(api.get(offers+"/"+oid).status_code,200)
        self.assertEqual(api.post(deactivate,json={},headers=headers(st)).status_code,200)
        self.assertFalse(api.post(deactivate,json={},headers=headers(st)).json["active"])
        self.assertFalse(api.get(offers,headers=headers(st)).json["offers"][0]["active"])
        self.assertEqual(api.get(offers+"/"+oid).status_code,403)
        self.assertEqual(api.post(order_url,json={"offer_id":oid,"request_id":uuid.uuid4().hex}).status_code,403)
        self.assertEqual(api.get(order_url,headers=headers(st)).json["orders"],orders.json["orders"])
        self.assertEqual(api.get("/api/wallet/history",headers=headers(st)).status_code,200)
        self.assertEqual(api.post("/api/login",json={"username":"buyer","password":pw}).status_code,200)
        # A different offer with an unfinished registration cannot generate a charge after revocation.
        second=api.post(offers,json=payload,headers=headers(st)).json["offer_id"]
        pending={"offer_id":second,"request_id":uuid.uuid4().hex}
        self.assertEqual(api.post(order_url,json=pending).status_code,201)
        other_registration={**registration,**pending,"email":"second@example.invalid","username":"secondbuyer"}
        self.assertEqual(api.post(url,json=other_registration).status_code,201)
        self.assertEqual(api.post(offers+"/"+second+"/deactivate",json={},headers=headers(st)).status_code,200)
        self.assertEqual(api.post(charge_url,json=pending).status_code,403)

        # Reuse the same wallet for a second panel sale and a confirmed MAC fixture.
        from firestore_activation import activate_annual
        from firestore_mac_sale_wallet import credit_fixture_mac_sale
        installation=uuid.uuid4().hex
        db.collection("installations").document(installation).set({"owner_id":seller,"blocked":False,"expires_at":0})
        db.collection("credit_wallets").document(seller).set({"balance":2},merge=True)
        activation=uuid.uuid4().hex
        activate_annual(db,seller,installation,activation,3000,500)
        self.assertEqual(api.get("/api/wallet",headers=headers(st)).json["available_cents"],0)
        with self.assertRaises(AuthError):
            credit_fixture_mac_sale(db,activation,"fixture_mac",2999,"BRL")
        mac_credit=credit_fixture_mac_sale(db,activation,"fixture_mac",3000,"BRL")
        self.assertEqual(mac_credit,credit_fixture_mac_sale(db,activation,"fixture_mac",3000,"BRL"))
        with self.assertRaises(AuthError):
            credit_fixture_mac_sale(db,activation,"fixture_mac_duplicate",3000,"BRL")
        self.assertEqual(api.get("/api/wallet",headers=headers(st)).json["available_cents"],3000)
        third=api.post(offers,json=payload,headers=headers(st)).json["offer_id"]
        purchase={"offer_id":third,"request_id":uuid.uuid4().hex}
        third_order=api.post(order_url,json=purchase).json["order_id"]
        self.assertEqual(api.post(url,json={**registration,**purchase,"username":"thirdbuyer","email":"third@example.invalid"}).status_code,201)
        third_charge=api.post(charge_url,json=purchase).json["charge_id"]
        confirm_fixture_payment(db,third_charge,5000,"BRL","fixture_third")
        fulfill_fixture_order(db,third_order,"fixture_third")
        credit_fixture_sale(db,third_order,"fixture_third")
        self.assertEqual(api.get("/api/wallet",headers=headers(st)).json["available_cents"],8000)
        entries=api.get("/api/wallet/history",headers=headers(st)).json["entries"]
        self.assertEqual(sum(x["amount_cents"] for x in entries if x["kind"]=="mac_sale"),3000)
        self.assertEqual(sum(x["amount_cents"] for x in entries if x["kind"]=="panel_sale"),10000)
        self.assertEqual(api.get("/api/wallet/history",headers=headers(mt)).json["entries"],[])
        combined=api.post("/api/wallet/withdrawals",json={"request_id":"combined-withdrawal","amount_cents":8000},headers=headers(st))
        self.assertEqual(combined.status_code,200)
        self.assertEqual((combined.json["gross"],combined.json["net"],combined.json["fee"]),(8000,7760,240))
        self.assertEqual(wallet.document("founder").get().to_dict()["available"],150)
        settle(db,seller,"combined-withdrawal",True)
        settle(db,seller,"combined-withdrawal",True)
        self.assertEqual(wallet.document("founder").get().to_dict()["available"],150+240)
        self.assertEqual(wallet.document(seller).get().to_dict(),{"available":0,"reserved":0})
