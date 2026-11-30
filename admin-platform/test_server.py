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
if __name__=="__main__": unittest.main()
