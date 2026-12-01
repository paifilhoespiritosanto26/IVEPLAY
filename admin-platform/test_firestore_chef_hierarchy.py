"""Commercial CHEF financial isolation on the disposable emulator."""
import os
import unittest
import uuid
from google.cloud import firestore
from firestore_auth import bootstrap, login, create_panel, AuthError
from firestore_registration import create_invite, register_invited
from firestore_credits import transfer_credits
from firestore_activation import ActivationError

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires emulator")
class ChefHierarchyTests(unittest.TestCase):
    def test_chef_scope(self):
        db=firestore.Client(project="demo-chef-"+uuid.uuid4().hex[:12])
        pw="test-password-123456"
        try:
            root=bootstrap(db,"founder",pw)
            token=login(db,"founder",pw)["token"]
            invite=create_invite(db,token,"chef_master","credits")
            chef=register_invited(db,invite["code"],"Chef Test","chef@example.com","27999999999","chef",pw,pw)["id"]
            # Test fixture only: simulate completed email verification.
            db.collection("accounts").document(chef).update({"status":"active","email_verified":True})
            ct=login(db,"chef",pw)["token"]
            ultra=create_panel(db,ct,"ultra",pw,"ultra_master",365)["id"]
            other=create_panel(db,token,"other",pw,"ultra_master",365)["id"]
            self.assertTrue(transfer_credits(db,chef,ultra,500,uuid.uuid4().hex)["ok"])
            self.assertEqual(db.collection("credit_wallets").document(ultra).get().to_dict()["balance"],500)
            with self.assertRaises(ActivationError):
                transfer_credits(db,chef,other,1,uuid.uuid4().hex)
            with self.assertRaises(AuthError):
                create_invite(db,ct,"chef_master","credits")
            with self.assertRaises(AuthError):
                create_panel(db,login(db,"ultra",pw)["token"],"peer",pw,"ultra_master",30)
        finally:
            for col in db.collections():
                for doc in col.list_documents():
                    doc.delete()
            db.close()
