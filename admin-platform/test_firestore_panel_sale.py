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
        payload={"role":"master_revenda","mode":"monthly","days":30,"price_cents":15000}
        self.assertEqual(api.post(offers,json=payload).status_code,403)
        self.assertEqual(api.post(offers,json=payload,headers=headers(mt)).status_code,403)
        self.assertEqual(api.post(offers,json={**payload,"role":"chef_master"},headers=headers(st)).status_code,403)
        out=api.post(offers,json=payload,headers=headers(st))
        self.assertEqual(out.status_code,201)
        oid=out.json["offer_id"]
        self.assertEqual(api.get("/panel-sale/"+oid).status_code,200)
        public=api.get(offers+"/"+oid)
        self.assertEqual(public.status_code,200)
        self.assertEqual(public.json["price_cents"],15000)
        self.assertNotIn("seller_id",public.json)
        order_url="/api/panel-sale/orders"
        request={"offer_id":oid,"request_id":uuid.uuid4().hex}
        self.assertEqual(api.post(order_url,json={**request,"price_cents":1}).status_code,400)
        order=api.post(order_url,json=request)
        self.assertEqual(order.status_code,201)
        self.assertEqual(order.json["price_cents"],15000)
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
        result=api.post(url,json=registration)
        self.assertEqual(result.status_code,201)
        self.assertFalse(result.json["account_created"])
        self.assertFalse(result.json["payment_enabled"])
        self.assertEqual(api.post(url,json=registration).status_code,403)
        self.assertFalse(db.collection("usernames").document(username_key("buyer")).get().exists)
        self.assertEqual(api.post("/api/login",json={"username":"buyer","password":pw}).status_code,403)
        self.assertFalse(db.collection("sim_wallets").document(seller).get().exists)
        staged=db.collection("sim_panel_sale_registrations").document(order_id).get().to_dict()
        self.assertNotEqual(staged["password_hash"],pw)
        self.assertNotIn("password",staged)
        self.assertEqual(staged["status"],"pending_payment_simulation")
        self.assertEqual(api.post(charge_url,json={**request,"amount_cents":1}).status_code,400)
        self.assertEqual(api.post(charge_url,json={**request,"status":"paid"}).status_code,400)
        charge=api.post(charge_url,json=request)
        self.assertEqual(charge.status_code,201)
        self.assertEqual(charge.json["amount_cents"],15000)
        self.assertEqual(charge.json["status"],"unpaid_simulation")
        self.assertFalse(charge.json["payment_enabled"])
        self.assertEqual(api.post(charge_url,json=request).json,charge.json)
        self.assertEqual(len(list(db.collection("sim_panel_sale_charges").stream())),1)
        self.assertFalse(db.collection("sim_wallets").document(seller).get().exists)
        self.assertFalse(db.collection("usernames").document(username_key("buyer")).get().exists)
