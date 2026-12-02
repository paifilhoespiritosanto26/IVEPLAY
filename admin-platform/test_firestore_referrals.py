"""Referral attribution tests against the disposable emulator."""
import os
import unittest
import uuid
import secrets
from io import BytesIO
import qrcode
from google.cloud import firestore
from firestore_auth import bootstrap, login, create_panel
from firestore_referrals import get_or_create_code, ReferralError
from firestore_devices import register
from firestore_api_pilot import create_app

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires emulator")
class ReferralTests(unittest.TestCase):
    def test_attribution(self):
        c=firestore.Client(project="demo-ref-"+uuid.uuid4().hex[:12])
        try:
            bootstrap(c,"chef","test-password-123456")
            root=login(c,"chef","test-password-123456")["token"]
            a=create_panel(c,root,"sellerA","test-password-123456","master_revenda",365)["id"]
            b=create_panel(c,root,"sellerB","test-password-123456","master_revenda",365)["id"]
            ca=get_or_create_code(c,login(c,"sellerA","test-password-123456")["token"])["code"]
            cb=get_or_create_code(c,login(c,"sellerB","test-password-123456")["token"])["code"]
            self.assertNotEqual(ca,cb)
            self.assertEqual(ca,get_or_create_code(c,login(c,"sellerA","test-password-123456")["token"])["code"])
            key=secrets.token_hex(32)
            first=register(c,"original",key,ca)
            second=register(c,"original",key,cb)
            self.assertEqual(first["id"],second["id"])
            self.assertEqual(c.collection("installations").document(first["id"]).get().to_dict()["owner_id"],a)
            third=register(c,"original",secrets.token_hex(32),cb)
            self.assertEqual(c.collection("installations").document(third["id"]).get().to_dict()["owner_id"],b)
            with self.assertRaises(ReferralError):
                register(c,"original",secrets.token_hex(32),"INVALID")
        finally:
            for col in c.collections():
                for doc in col.list_documents():
                    doc.delete()
            c.close()

    def test_storefront_redirect(self):
        c=firestore.Client(project="demo-ref-"+uuid.uuid4().hex[:12])
        try:
            bootstrap(c,"founder","test-password-123456")
            root=login(c,"founder","test-password-123456")["token"]
            http=create_app(c).test_client()
            sellers=[]
            for name,price in (("sellerA",3000),("sellerB",5000)):
                create_panel(c,root,name,"test-password-123456","master_revenda",365)
                token=login(c,name,"test-password-123456")["token"]
                headers={"Authorization":"Bearer "+token}
                payload={"display_name":name,"annual_price_cents":price,"enabled":True}
                response=http.put("/api/storefront",headers=headers,json=payload)
                self.assertEqual(response.status_code,200)
                public_id=response.json["public_id"]
                code=get_or_create_code(c,token)["code"]
                sellers.append((headers,payload,public_id,code))
                response=http.get("/d/"+code+"/original")
                self.assertEqual(response.status_code,302)
                self.assertTrue(response.headers["Location"].startswith("/venda/"+public_id+"?"))
                offer=http.get("/api/storefront/"+public_id)
                self.assertEqual(offer.json["annual_price_cents"],price)
                self.assertFalse(offer.json["payment_available"])
            self.assertNotEqual(sellers[0][2],sellers[1][2])
            headers,payload,public_id,code=sellers[0]
            self.assertEqual(http.put("/api/storefront",headers=headers,json={**payload,"enabled":False}).status_code,200)
            self.assertEqual(http.get("/d/"+code+"/original").status_code,404)
            self.assertEqual(http.get("/api/storefront/"+public_id).status_code,404)
            self.assertEqual(http.get("/d/"+sellers[1][3]+"/original").status_code,302)
            self.assertEqual(http.get("/d/INVALID/original").status_code,400)
        finally:
            for col in c.collections():
                for doc in col.list_documents():
                    doc.delete()
            c.close()

    def test_storefront_qr(self):
        c=firestore.Client(project="demo-ref-"+uuid.uuid4().hex[:12])
        try:
            bootstrap(c,"founder","test-password-123456")
            root=login(c,"founder","test-password-123456")["token"]
            http=create_app(c).test_client()
            root_headers={"Authorization":"Bearer "+root}
            self.assertEqual(http.put("/api/admin/config",headers=root_headers,json={"portal_url":"https://example.com/"}).status_code,200)
            self.assertEqual(http.get("/api/storefront/qr").status_code,403)
            images=[]
            for name in ("sellerA","sellerB"):
                create_panel(c,root,name,"test-password-123456","master_revenda",365)
                headers={"Authorization":"Bearer "+login(c,name,"test-password-123456")["token"]}
                self.assertEqual(http.get("/api/storefront/qr",headers=headers).status_code,400)
                payload={"display_name":name,"annual_price_cents":3000,"enabled":True}
                saved=http.put("/api/storefront",headers=headers,json=payload)
                self.assertEqual(saved.status_code,200)
                result=http.get("/api/storefront/qr",headers=headers)
                self.assertEqual(result.status_code,200)
                self.assertEqual(result.mimetype,"image/png")
                expected=BytesIO()
                qrcode.make("https://example.com/venda/"+saved.json["public_id"]).save(expected,format="PNG")
                self.assertEqual(result.data,expected.getvalue())
                self.assertIn("no-store",result.headers["Cache-Control"])
                images.append(result.data)
                self.assertEqual(http.put("/api/storefront",headers=headers,json={**payload,"enabled":False}).status_code,200)
                self.assertEqual(http.get("/api/storefront/qr",headers=headers).status_code,400)
            self.assertNotEqual(images[0],images[1])
        finally:
            for col in c.collections():
                for doc in col.list_documents():
                    doc.delete()
            c.close()

    def test_pix_settings_isolation(self):
        c=firestore.Client(project="demo-ref-"+uuid.uuid4().hex[:12])
        try:
            bootstrap(c,"founder","test-password-123456")
            root=login(c,"founder","test-password-123456")["token"]
            http=create_app(c).test_client()
            endpoint="/api/storefront/pix-settings"
            self.assertEqual(http.get(endpoint).status_code,403)
            sellers=[]
            for name in ("sellerA","sellerB"):
                ident=create_panel(c,root,name,"test-password-123456","master_revenda",365)["id"]
                headers={"Authorization":"Bearer "+login(c,name,"test-password-123456")["token"]}
                self.assertFalse(http.get(endpoint,headers=headers).json["configured"])
                payload={"key_type":"email","key":name+"@example.com","holder":name,"city":"Vitoria"}
                self.assertEqual(http.put(endpoint,headers=headers,json=payload).status_code,200)
                self.assertNotIn("key",http.get(endpoint,headers=headers).json)
                sellers.append((ident,headers,payload))
            ident,headers,payload=sellers[0]
            self.assertEqual(http.put(endpoint,headers=headers,json={**payload,"key":"invalid"}).status_code,400)
            self.assertEqual(http.get(endpoint,headers=headers).json["holder"],"sellerA")
            self.assertEqual(http.get(endpoint,headers=sellers[1][1]).json["holder"],"sellerB")
            self.assertEqual(http.put(endpoint,headers=headers,json={**payload,"holder":"Updated","seller_id":sellers[1][0]}).status_code,200)
            self.assertEqual(http.get(endpoint,headers=sellers[1][1]).json["holder"],"sellerB")
            self.assertFalse(http.get(endpoint,headers={"Authorization":"Bearer "+root}).json["configured"])
            self.assertEqual(c.collection("seller_pix_settings").document(sellers[1][0]).get().to_dict()["key"],sellers[1][2]["key"])
        finally:
            for col in c.collections():
                for doc in col.list_documents():
                    doc.delete()
            c.close()

    def test_pix_preview_isolation(self):
        c=firestore.Client(project="demo-ref-"+uuid.uuid4().hex[:12])
        try:
            bootstrap(c,"founder","test-password-123456")
            root=login(c,"founder","test-password-123456")["token"]
            http=create_app(c).test_client()
            endpoint="/api/storefront/pix-preview"
            self.assertEqual(http.get(endpoint).status_code,403)
            sellers=[]
            for name,price in (("sellerA",3000),("sellerB",5000)):
                create_panel(c,root,name,"test-password-123456","master_revenda",365)
                headers={"Authorization":"Bearer "+login(c,name,"test-password-123456")["token"]}
                self.assertEqual(http.get(endpoint,headers=headers).status_code,400)
                offer={"display_name":name,"annual_price_cents":price,"enabled":True}
                self.assertEqual(http.put("/api/storefront",headers=headers,json=offer).status_code,200)
                self.assertEqual(http.get(endpoint,headers=headers).status_code,400)
                settings={"key_type":"email","key":name+"@example.com","holder":name,"city":"Vitoria"}
                self.assertEqual(http.put("/api/storefront/pix-settings",headers=headers,json=settings).status_code,200)
                response=http.get(endpoint,headers=headers)
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.json,{"format_valid":True,"amount_cents":price,"payment_available":False,"mode":"preview"})
                self.assertIn("no-store",response.headers["Cache-Control"])
                sellers.append((headers,offer))
            headers,offer=sellers[0]
            self.assertEqual(http.put("/api/storefront",headers=headers,json={**offer,"enabled":False}).status_code,200)
            self.assertEqual(http.get(endpoint,headers=headers).status_code,400)
            self.assertEqual(http.get(endpoint,headers=sellers[1][0]).json["amount_cents"],5000)
        finally:
            for col in c.collections():
                for doc in col.list_documents():
                    doc.delete()
            c.close()
