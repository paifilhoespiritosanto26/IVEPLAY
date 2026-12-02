import os
import unittest
import uuid
from unittest.mock import patch
from google.cloud import firestore
from firestore_login_limit import reserve_login_attempt, ACCOUNT_LIMIT, SOURCE_LIMIT, WINDOW
from firestore_auth import bootstrap
from firestore_api_pilot import create_app

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires emulator")
class LoginLimitTests(unittest.TestCase):
    def setUp(self):
        self.db=firestore.Client(project="demo-limit-"+uuid.uuid4().hex[:12])
        self.addCleanup(self.db.close)
    def test_account_and_window(self):
        for _ in range(ACCOUNT_LIMIT):
            self.assertEqual(reserve_login_attempt(self.db,"Seller","192.0.2.1",600),(True,0))
        self.assertEqual(reserve_login_attempt(self.db,"seller","192.0.2.1",601),(False,299))
        self.assertEqual(reserve_login_attempt(self.db,"other","192.0.2.1",601),(True,0))
        self.assertEqual(reserve_login_attempt(self.db,"seller","192.0.2.2",601),(True,0))
        self.assertEqual(reserve_login_attempt(self.db,"seller","192.0.2.1",900),(True,0))
    def test_source_limit(self):
        for i in range(SOURCE_LIMIT):
            self.assertTrue(reserve_login_attempt(self.db,"user"+str(i),"192.0.2.3",600)[0])
        self.assertEqual(reserve_login_attempt(self.db,"another","192.0.2.3",600),(False,WINDOW))
        self.assertTrue(reserve_login_attempt(self.db,"another","192.0.2.3",900)[0])
    def test_http_retry_and_untrusted_forwarded_header(self):
        password="test-password-123456"
        bootstrap(self.db,"founder",password)
        api=create_app(self.db).test_client()
        with patch("firestore_login_limit.time", new=__import__("types").SimpleNamespace(time=lambda:600)):
            for i in range(ACCOUNT_LIMIT):
                result=api.post("/api/login",json={"username":"founder","password":"wrong"},headers={"X-Forwarded-For":"192.0.2."+str(i+1)})
                self.assertEqual(result.status_code,403)
            result=api.post("/api/login",json={"username":"founder","password":password},headers={"X-Forwarded-For":"198.51.100.1"})
            self.assertEqual(result.status_code,429)
            self.assertEqual(result.headers["Retry-After"],str(WINDOW))
            self.assertEqual(result.headers["Cache-Control"],"no-store")
        with patch("firestore_login_limit.time", new=__import__("types").SimpleNamespace(time=lambda:900)):
            self.assertEqual(api.post("/api/login",json={"username":"founder","password":password}).status_code,200)
