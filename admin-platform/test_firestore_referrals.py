"""Referral attribution tests against the disposable emulator."""
import os
import unittest
import uuid
import secrets
from google.cloud import firestore
from firestore_auth import bootstrap, login, create_panel
from firestore_referrals import get_or_create_code, ReferralError
from firestore_devices import register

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
