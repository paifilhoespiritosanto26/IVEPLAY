import os, tempfile, unittest
import server

class ActivationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        server.DB=os.path.join(self.tmp.name,"test.sqlite")
        os.environ["IVEPLAY_ADMIN_PASSWORD"]="test-password-not-production"
        server.init()
        self.client=server.app.test_client()
        self.admin=self.login("admin","test-password-not-production")
    def tearDown(self): self.tmp.cleanup()
    def login(self,u,p):
        r=self.client.post("/api/login",json={"username":u,"password":p})
        self.assertEqual(r.status_code,200)
        return {"Authorization":"Bearer "+r.json["token"]}
    def panel(self,headers,u,role,days=30):
        return self.client.post("/api/panels",headers=headers,json={"username":u,"password":"test-password-123","role":role,"days":days})
    def test_roles_and_expiry(self):
        u=self.panel(self.admin,"ultra","ultra_master",365)
        self.assertEqual(u.status_code,201)
        ultra=self.login("ultra","test-password-123")
        m=self.panel(ultra,"master","master_revenda")
        self.assertEqual(m.status_code,201)
        master=self.login("master","test-password-123")
        self.assertEqual(self.panel(master,"illegal","ultra_master").status_code,403)
        self.assertEqual(self.client.patch("/api/panels/"+u.json["id"],headers=self.admin,json={"status":"blocked"}).status_code,200)
        self.assertEqual(self.client.get("/api/clients",headers=master).status_code,403)
    def test_trial(self):
        k="a"*64
        r=self.client.post("/api/device/register",json={"app":"original","device_key":k})
        self.assertEqual(r.status_code,201)
        path="/api/device/"+r.json["id"]
        headers={"Authorization":"Bearer "+k}
        self.assertEqual(self.client.get(path).status_code,401)
        t=self.client.post(path+"/trial",headers=headers)
        self.assertEqual(t.status_code,200)
        self.assertTrue(t.json["active"])
        self.assertEqual(t.json["expires_at"]-t.json["server_time"],259200)
        self.assertEqual(self.client.post(path+"/trial",headers=headers).status_code,409)
    def test_annual_credit_and_idempotency(self):
        m=self.panel(self.admin,"seller","master_revenda")
        self.assertEqual(m.status_code,201)
        seller=self.login("seller","test-password-123")
        data={"target_id":m.json["id"],"quantity":1,"request_id":"transfer-test-0001"}
        for _ in range(2):
            self.assertEqual(self.client.post("/api/credits/transfer",headers=self.admin,json=data).status_code,200)
        self.assertEqual(self.client.get("/api/credits",headers=seller).json["balance"],1)
        k="b"*64
        d=self.client.post("/api/device/register",json={"app":"premium","device_key":k}).json
        pairing=self.client.post("/api/device/"+d["id"]+"/claim-code",headers={"Authorization":"Bearer "+k})
        self.assertEqual(pairing.status_code,200)
        claim={"app":"premium","mac":d["mac"],"claim_code":pairing.json["claim_code"]}
        self.assertEqual(self.client.post("/api/clients/claim",headers=seller,json={**claim,"claim_code":"wrong"}).status_code,403)
        self.assertEqual(self.client.post("/api/clients/claim",headers=seller,json=claim).status_code,200)
        self.assertEqual(self.client.post("/api/clients/claim",headers=seller,json=claim).status_code,409)
        path="/api/clients/"+d["id"]+"/activate"
        sale={"request_id":"activation-test-01","sale_cents":3000,"cost_cents":500}
        first=self.client.post(path,headers=seller,json=sale)
        self.assertEqual(first.status_code,200)
        self.assertLessEqual(abs(first.json["expires_at"]-server.now()-365*86400),2)
        self.assertEqual(self.client.post(path,headers=seller,json=sale).status_code,200)
        self.assertEqual(self.client.post(path,headers=seller,json={**sale,"request_id":"activation-test-02"}).status_code,409)
        self.assertEqual(self.client.get("/api/credits",headers=seller).json["balance"],0)
        self.assertEqual(self.client.get("/api/finance",headers=seller).json["gross_margin_cents"],2500)
    def test_monthly_unlimited(self):
        u=self.panel(self.admin,"monthly","ultra_master",365)
        ultra=self.login("monthly","test-password-123")
        self.assertFalse(self.client.get("/api/credits",headers=ultra).json["unlimited"])
        self.assertEqual(self.client.post("/api/subscriptions/"+u.json["id"],headers=self.admin,json={"request_id":"subscription-0001","monthly_price_cents":10000}).status_code,200)
        self.assertTrue(self.client.get("/api/credits",headers=ultra).json["unlimited"])
        with server.db() as c:
            c.execute("UPDATE credit_wallets SET unlimited_until=? WHERE account_id=?",(server.now()-1,u.json["id"]))
        self.assertFalse(self.client.get("/api/credits",headers=ultra).json["unlimited"])
    def test_storefront_isolation(self):
        first=self.panel(self.admin,"store1","master_revenda")
        second=self.panel(self.admin,"store2","master_revenda")
        self.assertEqual(first.status_code,201)
        self.assertEqual(second.status_code,201)
        a=self.login("store1","test-password-123")
        b=self.login("store2","test-password-123")
        offer={"display_name":"Loja A","annual_price_cents":3000,"enabled":True}
        self.assertEqual(self.client.put("/api/storefront",json=offer).status_code,401)
        saved=self.client.put("/api/storefront",headers=a,json=offer)
        self.assertEqual(saved.status_code,200)
        url="/api/storefront/"+saved.json["public_id"]
        public=self.client.get(url).json
        self.assertEqual(public["annual_price_cents"],3000)
        self.assertFalse(public["payment_available"])
        self.assertNotIn("account_id",public)
        self.assertIsNone(self.client.get("/api/storefront",headers=b).json)
        other=self.client.put("/api/storefront",headers=b,json={**offer,"display_name":"Loja B","annual_price_cents":4000,"account_id":first.json["id"]})
        self.assertEqual(other.status_code,200)
        self.assertNotEqual(other.json["public_id"],saved.json["public_id"])
        self.assertEqual(self.client.get(url).json["annual_price_cents"],3000)
        edit=self.client.put("/api/storefront",headers=a,json={**offer,"annual_price_cents":3500})
        self.assertEqual(edit.json["public_id"],saved.json["public_id"])
        self.assertEqual(self.client.get(url).json["annual_price_cents"],3500)
        self.assertEqual(self.client.patch("/api/panels/"+first.json["id"],headers=self.admin,json={"status":"blocked"}).status_code,200)
        self.assertEqual(self.client.get(url).status_code,404)
    def test_catalog_permissions(self):
        panel=self.panel(self.admin,"catalogseller","master_revenda")
        self.assertEqual(panel.status_code,201)
        seller=self.login("catalogseller","test-password-123")
        initial=self.client.get("/api/admin/apps",headers=self.admin).json
        self.assertEqual({x["id"] for x in initial},{"original","premium","pro","ultra_hd"})
        self.assertEqual(self.client.get("/api/admin/apps",headers=seller).status_code,403)
        data={"name":"IVEPLAY Test","version":"1.0","download_url":"https://example.com/test.apk","downloader_code":"123456","published":True}
        self.assertEqual(self.client.put("/api/admin/apps/testapp",headers=seller,json=data).status_code,403)
        self.assertEqual(self.client.put("/api/admin/apps/testapp",headers=self.admin,json=data).status_code,200)
        self.assertEqual(self.client.get("/api/apps").json[0]["id"],"testapp")
        self.assertEqual(self.client.put("/api/admin/apps/testapp",headers=self.admin,json={**data,"published":False}).status_code,200)
        self.assertEqual(self.client.get("/api/apps").json,[])
        self.assertEqual(self.client.post("/api/device/register",json={"app":"cronosplay","device_key":"c"*64}).status_code,400)
    def test_portal_configuration(self):
        from unittest.mock import patch
        self.assertEqual(self.panel(self.admin,"portal_seller","master_revenda").status_code,201)
        seller=self.login("portal_seller","test-password-123")
        with patch.dict(os.environ,{"IVEPLAY_PORTAL_URL":"","RENDER_EXTERNAL_URL":"https://example.onrender.com/"}):
            self.assertEqual(self.client.get("/api/config").json["portal_url"],"https://example.onrender.com")
            self.assertEqual(self.client.get("/api/config",headers={"Host":"untrusted.example"}).json["portal_url"],"https://example.onrender.com")
            data={"portal_url":"https://activation.example.com/"}
            self.assertEqual(self.client.put("/api/admin/config",json=data).status_code,401)
            self.assertEqual(self.client.put("/api/admin/config",headers=seller,json=data).status_code,403)
            for invalid in ["http://example.com","javascript:alert(1)","https://user:pass@example.com","https://example.com/?q=1","https://example.com/#fragment","https://example.com:8080"]:
                self.assertEqual(self.client.put("/api/admin/config",headers=self.admin,json={"portal_url":invalid}).status_code,400)
            self.assertEqual(self.client.put("/api/admin/config",headers=self.admin,json=data).status_code,200)
            self.assertEqual(self.client.get("/api/config").json["portal_url"],"https://activation.example.com")
            self.assertEqual(self.client.get("/api/config").headers["Cache-Control"],"no-store")
    def test_gallery_upload_and_permissions(self):
        from io import BytesIO
        from PIL import Image
        self.assertEqual(self.panel(self.admin,"gallery_seller","master_revenda").status_code,201)
        seller=self.login("gallery_seller","test-password-123")
        endpoint="/api/admin/apps/original/gallery"
        def photo():
            b=BytesIO()
            Image.new("RGB",(320,180),"orange").save(b,"PNG")
            b.seek(0)
            return {"image":(b,"test.png")}
        self.assertEqual(self.client.post(endpoint+"/upload",headers=seller,data=photo()).status_code,403)
        self.assertEqual(self.client.post(endpoint+"/upload",data=photo()).status_code,401)
        self.assertEqual(self.client.post(endpoint+"/upload",headers=self.admin,data={"image":(BytesIO(b"not an image"),"bad.png")}).status_code,400)
        result=self.client.post(endpoint+"/upload",headers=self.admin,data=photo())
        self.assertEqual(result.status_code,201)
        url=result.json["url"]
        img=self.client.get(url)
        self.assertEqual(img.status_code,200)
        self.assertEqual(img.mimetype,"image/webp")
        gallery={"gallery":[{"url":url,"label":"Tela inicial"}]}
        self.assertEqual(self.client.put(endpoint,headers=seller,json=gallery).status_code,403)
        self.assertEqual(self.client.put("/api/admin/apps/pro/gallery",headers=self.admin,json=gallery).status_code,400)
        self.assertEqual(self.client.put(endpoint,headers=self.admin,json=gallery).status_code,200)
        apps=self.client.get("/api/admin/apps",headers=self.admin).json
        self.assertEqual(next(a for a in apps if a["id"]=="original")["gallery"],gallery["gallery"])
        self.assertEqual(self.client.put(endpoint,headers=self.admin,json={"gallery":[]}).status_code,200)
        apps=self.client.get("/api/admin/apps",headers=self.admin).json
        self.assertEqual(next(a for a in apps if a["id"]=="original")["gallery"],[])
if __name__=="__main__": unittest.main()
