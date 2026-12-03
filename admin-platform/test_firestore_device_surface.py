import os
import secrets
import unittest
import uuid
from unittest.mock import patch
from google.cloud import firestore
from firestore_device_surface import create_device_app

class GuardTests(unittest.TestCase):
    def test_refuses_missing_emulator(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                create_device_app(None)

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class SurfaceTests(unittest.TestCase):
    def test_mutation_limit(self):
        from firestore_device_limit import reserve, LIMITS
        db = firestore.Client(project="demo-limit-"+uuid.uuid4().hex[:10])
        try:
            for _ in range(LIMITS["register"]):
                self.assertEqual(reserve(db,"register","127.0.0.1",now=600),(True,0))
            self.assertEqual(reserve(db,"register","127.0.0.1",now=600),(False,300))
            self.assertEqual(reserve(db,"trial","127.0.0.1",now=600),(True,0))
            self.assertEqual(reserve(db,"register","127.0.0.2",now=600),(True,0))
            self.assertEqual(reserve(db,"register","127.0.0.1",now=900),(True,0))
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()

    def test_device_only(self):
        db = firestore.Client(project="demo-surface-"+uuid.uuid4().hex[:10])
        try:
            http = create_device_app(db).test_client()
            for path in ("/api/login", "/api/admin/apps", "/api/panels", "/api/wallet", "/api/support/history"):
                for method in ("GET", "POST"):
                    self.assertEqual(http.open(path, method=method).status_code,404)
            key = secrets.token_hex(32)
            r = http.post("/api/device/register",json={"app":"pro","device_key":key})
            self.assertEqual(r.status_code,201)
            path="/api/device/"+r.json["id"]
            self.assertEqual(http.get(path).status_code,400)
            headers={"Authorization":"Bearer "+key}
            self.assertFalse(http.get(path,headers=headers).json["active"])
            self.assertTrue(http.post(path+"/trial",headers=headers).json["active"])
            self.assertEqual(http.post(path+"/trial",headers=headers).status_code,400)
            self.assertEqual(http.get(path,headers=headers).headers["Cache-Control"],"no-store")
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()
