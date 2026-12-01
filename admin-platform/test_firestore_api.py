"""HTTP integration tests using only the disposable Firestore emulator."""
import os
import secrets
import unittest
import uuid
from google.cloud import firestore
from firestore_auth import bootstrap
from firestore_api_pilot import create_app

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires Firestore emulator")
class ApiTests(unittest.TestCase):
    def setUp(self):
        self.db=firestore.Client(project="demo-api-"+uuid.uuid4().hex[:12])
        self.root=bootstrap(self.db,"chef","test-password-123456")
        self.http=create_app(self.db).test_client()
        self.chef=self.login("chef","test-password-123456")
    def tearDown(self):
        for col in self.db.collections():
            for doc in col.list_documents():
                doc.delete()
        self.db.close()
    def login(self,user,password):
        r=self.http.post("/api/login",json={"username":user,"password":password})
        self.assertEqual(r.status_code,200)
        return r.json["token"]
    def call(self,method,path,token=None,data=None):
        return self.http.open(path,method=method,json=data,headers={"Authorization":"Bearer "+token} if token else {})
    def panel(self,token,name,role):
        r=self.call("POST","/api/panels",token,{"username":name,"password":"test-password-123456","role":role,"days":365})
        self.assertEqual(r.status_code,201)
        return r.json["id"],self.login(name,"test-password-123456")
    def test_financial_and_device_flow(self):
        master,mt=self.panel(self.chef,"master","master_revenda")
        other,ot=self.panel(self.chef,"other","master_revenda")
        self.assertEqual(self.call("GET","/api/credits").status_code,403)
        data={"target_id":master,"quantity":3,"request_id":"transfer-"+uuid.uuid4().hex}
        self.assertEqual(self.call("POST","/api/credits/transfer",self.chef,data).status_code,200)
        self.assertTrue(self.call("POST","/api/credits/transfer",self.chef,data).json["replayed"])
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],3)
        self.assertEqual(self.call("POST","/api/credits/transfer",mt,{**data,"target_id":other,"request_id":uuid.uuid4().hex}).status_code,409)
        key=secrets.token_hex(32)
        r=self.call("POST","/api/device/register",data={"app":"original","device_key":key})
        self.assertEqual(r.status_code,201)
        ident,mac=r.json["id"],r.json["mac"]
        code=self.call("POST",f"/api/device/{ident}/claim-code",key).json["claim_code"]
        self.assertEqual(self.call("POST","/api/clients/claim",mt,{"app":"original","mac":mac,"claim_code":code}).status_code,200)
        self.assertEqual(self.call("PATCH",f"/api/clients/{ident}",ot,{"blocked":True}).status_code,403)
        self.assertEqual(self.call("POST",f"/api/clients/{ident}/activate",ot,{"request_id":uuid.uuid4().hex}).status_code,409)
        self.assertEqual(self.call("POST",f"/api/clients/{ident}/activate",mt,{"request_id":uuid.uuid4().hex}).status_code,200)
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],2)
        self.assertEqual(self.call("POST",f"/api/subscriptions/{master}",self.chef,{"request_id":uuid.uuid4().hex,"monthly_price_cents":10000}).status_code,200)
        self.assertTrue(self.call("GET","/api/credits",mt).json["unlimited"])
        self.assertEqual(self.call("POST",f"/api/clients/{ident}/activate",mt,{"request_id":uuid.uuid4().hex}).status_code,200)
        self.assertEqual(self.call("GET","/api/credits",mt).json["balance"],2)
        self.assertEqual(self.call("POST","/api/logout",mt).status_code,204)
        self.assertEqual(self.call("GET","/api/credits",mt).status_code,403)
