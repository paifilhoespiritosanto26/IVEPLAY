import os
import unittest
import uuid
from google.cloud import firestore
from firestore_auth import bootstrap, login, create_panel
from firestore_api_pilot import create_app

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class WalletAccessTests(unittest.TestCase):
    def test_wallet_isolation(self):
        db = firestore.Client(project="demo-wallet-access-"+uuid.uuid4().hex[:8])
        self.addCleanup(db.close)
        pw = "test-password-123456"
        bootstrap(db, "founder", pw)
        root = login(db, "founder", pw)["token"]
        a = create_panel(db, root, "seller-a", pw, "ultra_master", 365)["id"]
        b = create_panel(db, root, "seller-b", pw, "master_revenda", 365)["id"]
        at = login(db, "seller-a", pw)["token"]
        bt = login(db, "seller-b", pw)["token"]
        for ident, value in ((a, 10000), (b, 20000), ("founder", 300)):
            db.collection("sim_wallets").document(ident).set({"available":value,"reserved":0})
        api = create_app(db).test_client()
        self.assertEqual(api.get("/api/wallet").status_code, 403)
        for token, value, fee in ((at,10000,300),(bt,20000,300),(root,300,0)):
            response = api.get("/api/wallet?owner=founder", headers={"Authorization":"Bearer "+token})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json["available_cents"],value)
            self.assertEqual(response.json["withdrawal_fee_basis_points"],fee)
            self.assertFalse(response.json["real_withdrawals_enabled"])
            self.assertEqual(response.headers["Cache-Control"],"no-store")
