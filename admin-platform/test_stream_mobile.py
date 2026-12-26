"""End-to-end HTTP requests and real Firestore transactions with a fake provider."""
import base64
import os
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from unittest.mock import patch
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from google.cloud import firestore
import firestore_api_pilot
import firestore_auth as auth
import firestore_devices as devices
import sigma_panel
import stream_mobile as mobile
import streaming_center
from test_sigma_fsplay import TRIAL, MONTH


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "emulator required")
class MobileTests(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-iveplay-" + uuid.uuid4().hex[:10])
        self.addCleanup(self.db.close)
        self.app = firestore_api_pilot.create_app(self.db)
        mobile.register(self.app, self.db)
        sigma_panel.register(self.app, self.db)
        self.owner = auth.bootstrap(self.db, "chef", "only-for-emulator")
        self.session = auth.login(self.db, "chef", "only-for-emulator")["token"]
        self.private = rsa.generate_private_key(65537, 2048)
        self.pub = base64.b64encode(self.private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        self.key = "c"*64
        self.create("pro")
        self.enterContext(patch.dict(os.environ, SIGMA_API_TOKEN="offline"))
        self.push = self.enterContext(patch("notification_fcm.send_notice"))
        self.enterContext(patch("sigma_fsplay.http.client.HTTPSConnection", side_effect=AssertionError))

    def create(self, product):
        self.device = devices.register(self.db, product, self.key, automatic_trial=True)
        self.data = dict(id=self.device["id"], app=product, mac=self.device["mac"],
                         kind="trial", action="request", public=self.pub)
        self.doc = auth.ref(self.db, "installations", self.device["id"])

    def call(self, key=None, **values):
        data = {**self.data, **values}
        if data["action"] == "status":
            data.pop("public")
        return self.app.test_client().post("/api/streaming/mobile", json=data,
            headers={"Authorization": "Bearer " + (key or self.key)})

    def test_isolation(self):
        for data in [dict(key="b"*64), dict(app="original"), dict(mac="wrong"),
                     dict(cents=0), dict(kind="monthly"), dict(public="bad")]:
            self.assertEqual(self.call(**data).status_code, 400)
        for field, value in [("blocked", True), ("owner_id", "another"),
                             ("retired", True), ("recovery_pending", True), ("expires_at", 1)]:
            old = self.doc.get().to_dict().get(field)
            self.doc.update({field: value})
            self.assertEqual(self.call().status_code, 400)
            self.doc.update({field: old})
        self.push.assert_not_called()

    def test_expired_local_requires_verified_commercial(self):
        self.doc.update({"expires_at":1})
        with patch("stream_mobile.commercial_device",return_value=dict(app="pro",
                mac=self.data["mac"], key_hash=devices.digest(self.key))) as commercial:
            self.assertEqual(self.call(action="status").json["status"], "available")
            commercial.assert_called_once()
            commercial.return_value["app"] = "original"
            self.assertEqual(self.call(action="status").status_code, 400)
            self.doc.update({"blocked":True})
            self.assertEqual(self.call(action="status").status_code, 400)
            self.assertEqual(commercial.call_count, 2)

    def test_read_only_and_cancellation(self):
        self.assertEqual(self.call(action="status").json["status"], "available")
        self.assertFalse(mobile.mailbox(self.db,self.data["id"],"trial").get().exists)
        self.assertEqual(self.call().json["status"], "pending")
        box = mobile.mailbox(self.db,self.data["id"],"trial")
        first = box.get().to_dict()["order"]
        ref = streaming_center.orders(self.db, self.owner).document(first)
        ref.update({"state":"cancelled"})
        self.assertEqual(self.call(action="status").json["status"], "cancelled")
        self.assertEqual(self.call().json["status"], "pending")
        self.assertNotEqual(first, box.get().to_dict()["order"])
        self.assertEqual(self.push.call_count, 2)

    def test_unauthorized_and_missing_supplier(self):
        r = self.app.test_client().post("/api/streaming/mobile", json=self.data)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.headers.get("Cache-Control"),"no-store")
        with patch.dict(os.environ, SIGMA_API_TOKEN=""):
            self.assertEqual(self.call().status_code,400)
        self.push.assert_not_called()

    def test_concurrent(self):
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: self.call().get_json(), range(4)))
        self.assertEqual([x["status"] for x in results], ["pending"] * 4)
        self.assertEqual(self.push.call_count, 1)
        self.assertEqual(len(list(streaming_center.orders(self.db, self.owner).stream())), 1)

    def test_four_apps(self):
        for product in ("pro", "original", "premium", "ultra_hd"):
            if product != "pro":
                self.create(product)
            for kind in ("trial", "calendar"):
                self.data["kind"] = kind
                self.exercise(kind == "trial")

    def exercise(self, trial):
        self.assertEqual(self.call(action="status").json["status"], "available")
        self.assertEqual(self.call().json["status"], "pending")
        box = mobile.mailbox(self.db, self.data["id"], self.data["kind"])
        key = box.get().to_dict()["order"]
        ref = streaming_center.orders(self.db, self.owner).document(key)
        self.assertEqual(ref.get().to_dict()["cents"], 0 if trial else 2500)
        pkg = dict(TRIAL, is_adult=False) if trial else dict(MONTH, is_adult=False, duration=1, duration_in="months")
        expiry = int(time.time()) + (14400 if trial else 2592000)
        url = "https://example.test/get.php?username=test&password=only_in_memory"
        customer = dict(id="user", server_id="server", package_id=pkg["id"], status="ACTIVE",
            connections=1, is_trial=pkg["is_trial"], expires_at=datetime.fromtimestamp(
                expiry, timezone.utc).isoformat(), m3u_url=url)
        def issue(paid):
            return self.app.test_client().post("/api/founder/sigma/issue", json=dict(
                id=key, package=pkg["id"], server="server", confirmed=True, paid=paid,
                cost=pkg["credits"]), headers={"Authorization":"Bearer " + self.session})
        with patch("sigma_panel.catalog", return_value=[pkg]), patch("sigma_issue.create_customer",
                return_value=customer) as send, patch("sigma_issue.time.sleep"):
            self.doc.update({"blocked":True})
            self.assertEqual(issue(True).status_code, 400)
            self.doc.update({"blocked":False})
            if not trial:
                self.assertEqual(issue(False).status_code, 400)
            send.assert_not_called()
            self.assertEqual(issue(not trial).json, dict(status="issued", mobile=True, expiry=expiry))
            self.assertEqual(issue(True).status_code, 400)
            send.assert_called_once()
        result = self.call(action="status").json
        self.assertEqual(result["status"], "ready")
        self.assertNotIn("only_in_memory", str([result, box.get().to_dict(), ref.get().to_dict()]))
        raw = base64.b64decode(result["sealed"])
        aes = self.private.decrypt(raw[:256], padding.OAEP(
            mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA256(), label=None))
        self.assertEqual(AESGCM(aes).decrypt(raw[256:268], raw[268:], key.encode()).decode(), url)
        self.assertEqual(self.call(key="0"*64).status_code, 400)
        ref.update({"expires_at":1})
        self.assertEqual(self.call(action="status").json["status"], "used" if trial else "expired")
