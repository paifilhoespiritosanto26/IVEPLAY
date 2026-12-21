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
        for token, value, fee in ((at,10000,0),(bt,20000,0),(root,300,0)):
            response = api.get("/api/wallet?owner=founder", headers={"Authorization":"Bearer "+token})
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.json["available_cents"],value)
            self.assertEqual(response.json["withdrawal_fee_basis_points"],fee)
            self.assertFalse(response.json["real_withdrawals_enabled"])
            self.assertEqual(response.headers["Cache-Control"],"no-store")

    def test_withdrawal_and_history(self):
        from firestore_wallet_simulation import settle
        db = firestore.Client(project="demo-wallet-flow-"+uuid.uuid4().hex[:8])
        self.addCleanup(db.close)
        pw = "test-password-123456"
        bootstrap(db, "founder", pw)
        root = login(db, "founder", pw)["token"]
        seller = create_panel(db, root, "seller", pw, "ultra_master", 365)["id"]
        other = create_panel(db, root, "other", pw, "master_revenda", 365)["id"]
        st = login(db, "seller", pw)["token"]
        ot = login(db, "other", pw)["token"]
        wallet = db.collection("sim_wallets")
        wallet.document(seller).set({"available":10000,"reserved":0})
        wallet.document(other).set({"available":20000,"reserved":0})
        api = create_app(db).test_client()
        def headers(t):
            return {"Authorization":"Bearer "+t}
        url = "/api/wallet/withdrawals"
        payload = {"request_id":"req-1","amount_cents":10000,"owner":other}
        self.assertEqual(api.post(url,json=payload).status_code,403)
        for _ in range(2):
            out = api.post(url,json=payload,headers=headers(st))
            self.assertEqual(out.status_code,200)
            self.assertEqual((out.json["gross"],out.json["net"],out.json["fee"]),(10000,10000,0))
        self.assertEqual(wallet.document(other).get().to_dict()["available"],20000)
        self.assertEqual(wallet.document(seller).get().to_dict(),{"available":0,"reserved":10000})
        self.assertEqual(api.post(url,json={"request_id":"req-2","amount_cents":1},headers=headers(st)).status_code,400)
        settle(db,seller,"req-1",True)
        settle(db,seller,"req-1",True)
        self.assertFalse(wallet.document("founder").get().exists)
        for token, kind, count in ((root,"fee",0),(st,"withdrawal",1),(ot,"withdrawal",0)):
            out = api.get("/api/wallet/history",headers=headers(token))
            self.assertEqual(out.status_code,200)
            self.assertEqual(len(out.json["entries"]),count)
            if count:
                self.assertEqual(out.json["entries"][0]["kind"],kind)
        wallet.document("founder").set({"available":300,"reserved":0})
        out = api.post(url,json={"request_id":"root-1","amount_cents":300},headers=headers(root))
        self.assertEqual(out.status_code,200)
        self.assertEqual((out.json["net"],out.json["fee"]),(300,0))
        settle(db,"founder","root-1",False)
        self.assertEqual(wallet.document("founder").get().to_dict()["available"],300)
        out = api.post(url,json={"request_id":"root-2","amount_cents":300},headers=headers(root))
        self.assertEqual(out.status_code,200)
        settle(db,"founder","root-2",True)
        settle(db,"founder","root-2",True)
        self.assertEqual(wallet.document("founder").get().to_dict(),{"available":0,"reserved":0})
        self.assertEqual(len(list(wallet.document("founder").collection("fee_entries").stream())),0)
