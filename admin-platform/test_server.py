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
if __name__=="__main__": unittest.main()
