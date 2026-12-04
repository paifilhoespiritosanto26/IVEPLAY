"""Integration coverage for portal handoff; disposable emulator only."""
import os
import secrets
import unittest
import uuid
from unittest.mock import patch
from google.cloud import firestore
from firestore_devices import register, DeviceError, digest
from firestore_portal_handoff import issue, redeem

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires Firestore emulator")
class PortalHandoffTests(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-handoff-"+uuid.uuid4().hex[:10])
        self.key = secrets.token_hex(32)
        self.device = register(self.db, "pro", self.key)
        self.ident = self.device["id"]

    def tearDown(self):
        for collection in self.db.collections():
            for doc in collection.list_documents():
                doc.delete()
        self.db.close()

    def test_single_use_and_minimal_status(self):
        with self.assertRaises(DeviceError):
            issue(self.db, self.ident, secrets.token_hex(32))
        ticket = issue(self.db, self.ident, self.key)
        stored = self.db.collection("portal_handoffs").document(digest(ticket["code"])).get().to_dict()
        self.assertNotIn("code", stored)
        result = redeem(self.db, ticket["code"])
        self.assertEqual(result["mac"], self.device["mac"])
        self.assertEqual(result["app"], "pro")
        self.assertEqual(set(result), {"app","mac","active","blocked","expires_at","trial_available","license_kind","server_time"})
        with self.assertRaises(DeviceError):
            redeem(self.db, ticket["code"])

    def test_expiration_and_rotation(self):
        with patch("firestore_portal_handoff.time") as clock:
            clock.time.return_value = 1000
            ticket = issue(self.db, self.ident, self.key)
        self.assertEqual(ticket["expires_at"],1120)
        with patch("firestore_portal_handoff.time") as clock:
            clock.time.return_value = 1120
            with self.assertRaises(DeviceError):
                redeem(self.db, ticket["code"])
        ticket = issue(self.db, self.ident, self.key)
        self.db.collection("installations").document(self.ident).update({"key_hash":digest(secrets.token_hex(32))})
        with self.assertRaises(DeviceError):
            redeem(self.db, ticket["code"])

    def test_retired_installation(self):
        ticket = issue(self.db, self.ident, self.key)
        self.db.collection("installations").document(self.ident).update({"retired":True})
        with self.assertRaises(DeviceError):
            redeem(self.db, ticket["code"])
        with self.assertRaises(DeviceError):
            issue(self.db, self.ident, self.key)
