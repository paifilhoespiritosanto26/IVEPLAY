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

    def test_budget_rejects_before_database_access(self):
        from unittest.mock import Mock
        db = Mock(project="demo-budget")
        with patch("firestore_device_surface.PilotBudget") as budget:
            budget.return_value.reserve.return_value = False
            http = create_device_app(db).test_client()
            for method,path in (("POST","/api/device/register"),("GET","/api/device/id"),("POST","/api/device/id/trial"),("POST","/api/device/id/claim-code"),("GET","/api/device/id/streaming-offer")):
                response = http.open(path,method=method)
                self.assertEqual(response.status_code,429)
            self.assertEqual(http.get("/health").status_code,200)
            db.collection.assert_not_called()

    def test_persistent_budget_across_app_restarts(self):
        from firestore_persistent_pilot_budget import reserve_block
        db = firestore.Client(project="demo-persistent-"+uuid.uuid4().hex[:10])
        doc = db.collection("system").document("private_pilot_budget_v1")
        try:
            # Missing budget must refuse admission rather than create a default.
            http = create_device_app(db, persistent=True).test_client()
            self.assertEqual(http.get("/api/device/id").status_code,429)
            self.assertFalse(doc.get().exists)
            doc.create({"enabled":True,"remaining":100})
            first = create_device_app(db, persistent=True).test_client()
            # Unauthenticated status request consumes admission but reaches validation.
            self.assertEqual(first.get("/api/device/id").status_code,400)
            self.assertEqual(doc.get().to_dict()["remaining"],0)
            self.assertEqual(first.get("/api/device/id").status_code,400)
            second = create_device_app(db, persistent=True).test_client()
            self.assertEqual(second.get("/api/device/id").status_code,429)
            self.assertEqual(second.get("/health").status_code,200)
            self.assertEqual(reserve_block(db),0)
        finally:
            doc.delete()
            db.close()

    def test_private_enrollment_before_budget(self):
        import hashlib
        from unittest.mock import Mock
        key = "a"*64
        expected = hashlib.sha256(key.encode()).hexdigest()
        db = Mock(project="demo-enrollment")
        with patch("firestore_device_surface.PilotBudget") as local, patch("firestore_device_surface.PersistentPilotBudget") as persistent:
            http = create_device_app(db,persistent=True,enrollment_hash=expected).test_client()
            self.assertEqual(http.post("/api/device/register",json={"app":"premium","device_key":key}).status_code,403)
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":"b"*64}).status_code,403)
            self.assertEqual(http.get("/api/device/id",headers={"Authorization":"Bearer "+"b"*64}).status_code,403)
            local.return_value.reserve.assert_not_called()
            persistent.return_value.reserve.assert_not_called()
            db.collection.assert_not_called()
            local.return_value.reserve.return_value = True
            persistent.return_value.reserve.return_value = False
            self.assertEqual(http.post("/api/device/register",json={"app":"pro","device_key":key}).status_code,429)
            persistent.return_value.reserve.assert_called_once()
            self.assertEqual(http.get("/health").status_code,200)
        with self.assertRaises(RuntimeError):
            create_device_app(db,enrollment_hash=expected)

    def test_expired_trial_cannot_restart(self):
        db = firestore.Client(project="demo-trial-"+uuid.uuid4().hex[:10])
        try:
            http = create_device_app(db).test_client()
            key = secrets.token_hex(32)
            r = http.post("/api/device/register",json={"app":"pro","device_key":key})
            self.assertEqual(r.status_code,201)
            ident = r.json["id"]
            path = "/api/device/"+ident
            headers = {"Authorization":"Bearer "+key}
            before = http.get(path,headers=headers).json
            self.assertFalse(before["trial_used"])
            self.assertTrue(before["trial_available"])
            first = http.post(path+"/trial",headers=headers).json
            self.assertTrue(first["trial_used"])
            self.assertTrue(first["active"])
            self.assertEqual(first["expires_at"]-first["server_time"],3*86400)
            doc = db.collection("installations").document(ident)
            expiry = first["server_time"]-1
            doc.update({"expires_at":expiry})
            # New app instance and same identity must not restore trial.
            http = create_device_app(db).test_client()
            expired = http.get(path,headers=headers).json
            self.assertTrue(expired["trial_used"])
            self.assertFalse(expired["trial_available"])
            self.assertFalse(expired["active"])
            self.assertEqual(http.post(path+"/trial",headers=headers).status_code,400)
            self.assertEqual(doc.get().to_dict()["expires_at"],expiry)
            self.assertEqual(doc.get().to_dict()["trial_started_at"],first["server_time"])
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
