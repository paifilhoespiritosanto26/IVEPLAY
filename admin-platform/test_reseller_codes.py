"""Actual portal, authenticated panels, two Firestore emulators and a fake Pix transport."""
from concurrent.futures import ThreadPoolExecutor
import os
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch
from google.cloud import firestore

import commercial_resellers
import firestore_auth as auth
import founder_mac_view
import reseller_codes as codes
import stream_mobile
import test_catalog_checkout as fixture


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"Local emulator required")
class SellerChoice(unittest.TestCase):
    def setUp(self):
        self.case = c = fixture.CatalogCheckout()
        self.addCleanup(c.doCleanups)
        c.setUp()
        self.db=c.b
        self.panel=c.a
        self.now=int(time.time())
        self.sellers={}
        self.sessions={}
        source=c.panel.extensions["iveplay_catalog_client"]
        codes.register(c.panel,source)
        @c.panel.errorhandler(auth.AuthError)
        def forbidden(exc):
            return {"error":"forbidden"},403
        self.enterContext(patch.dict(os.environ,MP_PRODUCTION_SELLER_ID="555"))
        for char,merchant in (("d","123"),("e","456")):
            uid=char*32
            actor=dict(id=uid,role="master_revenda",status="active",parent_id=c.owner,created_at=1,mode="credits")
            self.panel.document("accounts/"+uid).set(actor)
            self.panel.document("seller_profiles/"+uid).set(dict(display_name="Loja "+char,enabled=True))
            token=char*43
            self.panel.document("sessions/"+auth.digest(token)).set(dict(account_id=uid,expires_at=self.now+3600))
            self.sessions[char]=token
            seller,records=commercial_resellers.plan(uid,actor,dict(account_id=uid,balance=1),self.now)
            self.sellers[char]=seller
            records["credit_wallets"]["balance"]=3
            for name,value in records.items():
                self.db.document(name+"/"+seller).set(value)
            os.environ["MP_AUTHORIZED_SELLER_"+seller.upper()]=merchant
            os.environ["MP_OAUTH_TOKEN_"+merchant]="APP_USR-local-only"
        def wrap(client):
            return SimpleNamespace(collection=client.collection,transaction=client.transaction,close=lambda:None)
        self.enterContext(patch("mac_commercial_client.create_commercial_client",return_value=wrap(c.b)))
        self.enterContext(patch("commercial_resellers.private_client",return_value=wrap(c.a)))
        c.register()
        self.base=c.local.get().update_time
        self.session=c.post("redeem",ticket=c.ticket()).json["checkout_token"]
        self.path="/api/clients/reseller-code"

    def post_choice(self,session,**payload):
        return self.case.http.post("/api/commercial/mac/seller-code",
            json=dict(installation_id=self.case.ident,**payload),headers={"Authorization":"Bearer "+session})
    def choice(self,action,challenge=""):
        return self.post_choice(self.session,action=action,challenge=challenge)

    def issue(self):
        res=self.choice("generate")
        self.assertEqual(res.status_code,200,res.json)
        self.assertRegex(res.json["code"],r"^IVE-[A-Z2-9]{5}-[A-Z2-9]{5}$")
        self.assertLessEqual(res.json["code_expires_at"],int(time.time())+900)
        return res.json["code"]

    def claim(self,value,actor="d",action="claim"):
        with self.case.panel.test_client() as h:
            return h.post(self.path,json={"action":action,"code":value},
                headers={"Authorization":"Bearer "+self.sessions[actor]})

    def view(self):
        return self.case.post("mp-status",self.session).json

    def checkout(self):
        return self.case.post("mp-checkout",self.session,months=3,email="test@example.org")

    def test_verified_payment_to_reseller_only_once(self):
        c=self.case
        self.assertEqual(self.view()["choice"],"open")
        value=self.issue()
        self.assertNotIn(value,str(c.remote.get().to_dict()))
        preview=self.claim(value,action="preview")
        self.assertEqual(preview.status_code,200,preview.json)
        self.assertEqual(preview.json["suffix"],c.mac[-5:])
        self.assertNotIn(c.mac,preview.text)
        self.assertNotIn(c.ident,preview.text)
        self.assertEqual(self.view()["choice"],"waiting")
        result=self.claim(value)
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(self.claim(value,"e").status_code,409)
        self.assertEqual(self.checkout().status_code,409)
        self.assertFalse(c.pix.calls)
        view=self.view()
        self.assertEqual((view["choice"],view["match"],view["seller_name"]),("claimed",result.json["match"],"Loja d"))
        self.assertEqual(self.choice("confirm","0"*32).status_code,409)
        self.assertEqual(self.choice("confirm",view["challenge"]).status_code,200)
        self.assertEqual(self.claim(value).status_code,409)
        self.assertEqual(self.choice("direct").status_code,409)
        self.assertEqual(self.choice("generate").status_code,409)
        self.assertEqual(self.view()["choice"],"confirmed")
        self.assertFalse(c.status()["active"])
        self.assertEqual(c.remote.get().to_dict()["owner_id"],self.sellers["d"])
        self.assertEqual(self.checkout().json["pix_code"],c.pix.code)
        self.assertEqual(self.checkout().json["status"],"pending")
        self.assertEqual(self.view()["pix_code"],c.pix.code)
        self.assertEqual(len(c.pix.calls),1)
        self.assertFalse(c.status()["active"])
        order=list(self.db.collection("mp_mac_orders").stream())[0].to_dict()
        self.assertEqual((order["seller"],order["binding"]["seller_id"]),("123",self.sellers["d"]))
        c.pix.order.update(status="processed",status_detail="accredited",total_paid_amount="5.00")
        c.pix.payment.update(status="processed",status_detail="accredited",paid_amount="5.00")
        for _ in range(2):
            self.assertEqual(self.view()["status"],"fulfilled")
        self.assertTrue(c.status()["active"])
        self.assertEqual(c.local.get().update_time,self.base)
        for actor,qty in (("d",2),("e",3)):
            self.assertEqual(self.db.document("credit_wallets/"+self.sellers[actor]).get().to_dict()["balance"],qty)
        receipts=list(self.db.collection("mp_mac_receipts").stream())
        self.assertEqual([r.to_dict()["seller_id"] for r in receipts],[self.sellers["d"]])
        with c.panel.app_context():
            @firestore.transactional
            def stream(tx):
                return stream_mobile.eligible(c.a,tx,c.ident,auth.digest(c.key),int(time.time()))
            self.assertEqual(stream(c.a.transaction())[0],c.owner)
        self.session=c.post("redeem",ticket=c.ticket()).json["checkout_token"]
        self.assertEqual(self.view()["choice"],"confirmed")
        self.assertEqual(self.choice("generate").status_code,409)
        self.panel.document("accounts/"+"d"*32).update({"status":"blocked"})
        self.assertTrue(c.status()["active"])

    def test_client_scope_and_new_renewal_for_original_seller(self):
        c=self.case
        self.assertEqual(self.claim(self.issue()).status_code,200)
        self.assertEqual(self.choice("confirm",self.view()["challenge"]).status_code,200)
        self.assertEqual(self.checkout().status_code,200)
        c.pix.order.update(status="processed",status_detail="accredited",total_paid_amount="5.00")
        c.pix.payment.update(status="processed",status_detail="accredited",paid_amount="5.00")
        self.assertEqual(self.view()["status"],"fulfilled")
        first=c.status()["expires_at"]
        rows=founder_mac_view.merge(self.db,self.sellers["d"],[])
        self.assertEqual([(r["mac"],r["license_kind"]) for r in rows],[(c.mac,"paid")])
        for other in (self.sellers["e"],c.seller):
            self.assertEqual(founder_mac_view.merge(self.db,other,[]),[])
        self.session=c.post("redeem",ticket=c.ticket()).json["checkout_token"]
        self.assertEqual(self.view()["choice"],"confirmed")
        c.pix.payment.update(id="PAY"+"3"*26,reference_id="457",status="action_required",status_detail="waiting_transfer")
        c.pix.payment.pop("paid_amount")
        with patch("test_mp_activation.OID","ORD"+"9"*26):
            self.assertEqual(self.checkout().status_code,200)
        orders=[r.to_dict() for r in self.db.collection("mp_mac_orders").stream()]
        self.assertEqual(len(orders),2)
        self.assertEqual({(o["seller"],o["binding"]["seller_id"]) for o in orders},{("123",self.sellers["d"])})
        self.assertEqual(c.status()["expires_at"],first)

    def test_no_assignment_without_trusted_receipt(self):
        c=self.case
        self.assertEqual(self.claim(self.issue()).status_code,200)
        self.assertEqual(self.choice("confirm",self.view()["challenge"]).status_code,200)
        self.db.document(codes.LINKS+"/"+c.ident).update({"confirmed":False})
        self.assertEqual(self.checkout().status_code,409)
        self.assertEqual(c.post("device-status").status_code,409)
        self.assertFalse(c.pix.calls)

    def test_cancel_revoke_and_old_session(self):
        c=self.case
        value=self.issue()
        self.assertEqual(self.claim(value).status_code,200)
        previous=self.view()["challenge"]
        fresh=c.post("redeem",ticket=c.ticket()).json["checkout_token"]
        self.assertEqual(self.choice("confirm",previous).status_code,409)
        self.session=fresh
        self.assertEqual(self.choice("direct").status_code,200)
        self.assertEqual(self.claim(value).status_code,409)
        self.assertEqual(self.choice("confirm",previous).status_code,409)
        self.assertEqual(c.remote.get().to_dict()["owner_id"],c.seller)
        self.assertNotIn("choice",self.view())
        self.assertFalse(c.pix.calls)

    def test_same_code_two_sellers(self):
        value=self.issue()
        with ThreadPoolExecutor(2) as ex:
            out=list(ex.map(lambda name:self.claim(value,name).status_code,["d","e"]))
        self.assertEqual(sorted(out),[200,409])
        self.assertEqual(self.case.remote.get().to_dict()["owner_id"],self.case.seller)
        self.assertFalse(self.case.pix.calls)

    def test_expired_replaced_and_no_transfer(self):
        value=self.issue()
        self.assertEqual(self.choice("generate").status_code,409)
        old=self.case.remote.get().to_dict()
        ref=self.db.document(codes.CODES+"/"+old["choice_digest"])
        ref.update({"expires_at":self.now-1})
        self.assertEqual(self.claim(value).status_code,409)
        self.assertEqual(self.view()["choice"],"expired")
        self.assertEqual(self.checkout().status_code,409)
        self.case.remote.update({"choice_generated":self.now-30})
        new=self.issue()
        self.assertNotEqual(value,new)
        self.assertFalse(ref.get().exists)
        self.assertEqual(self.claim(value).status_code,409)
        self.case.remote.update({"seller_choice":"direct"})
        self.assertEqual(self.claim(new).status_code,409)

    def test_unlinked_or_disabled_seller_cannot_receive(self):
        value=self.issue()
        seller=self.sellers["d"]
        wallet=self.db.document("credit_wallets/"+seller)
        wallet.update({"balance":0})
        self.assertEqual(self.claim(value).status_code,409)
        wallet.update({"balance":1})
        with patch.dict(os.environ,{"MP_AUTHORIZED_SELLER_"+seller.upper():"555"}):
            self.assertEqual(self.claim(value).status_code,409)
        self.assertEqual(self.claim(value).status_code,200)
        challenge=self.view()["challenge"]
        self.panel.document("accounts/"+"d"*32).update({"status":"blocked"})
        self.assertEqual(self.choice("confirm",challenge).status_code,409)
        self.assertEqual(self.case.remote.get().to_dict()["owner_id"],self.case.seller)
        self.assertFalse(self.case.pix.calls)

    def test_existing_and_pending_records_are_ineligible(self):
        c=self.case
        original=c.remote.get().to_dict()
        c.remote.update({"seller_choice":firestore.DELETE_FIELD})
        self.assertNotIn("choice",self.view())
        self.assertEqual(self.choice("generate").status_code,409)
        c.remote.set(dict(original,license_kind="paid",expires_at=self.now+999))
        self.assertEqual(self.choice("generate").status_code,409)
        c.remote.set(original)
        self.db.document("mp_mac_pending/"+c.ident).set({"reference":"prior"})
        self.assertEqual(self.choice("generate").status_code,409)
        self.assertFalse(c.pix.calls)

    def test_invalid_or_forged_requests(self):
        c=self.case
        self.assertEqual(c.http.post(self.path,json={}).status_code,403)
        self.assertEqual(self.post_choice(self.session,action="generate",challenge="",seller="fake").status_code,409)
        self.assertEqual(self.post_choice("z"*43,action="generate",challenge="").status_code,409)
        limit = codes.rate_limit
        with patch("reseller_codes.rate_limit",side_effect=lambda repo, seller, _:limit(repo, seller, self.now)):
            for _ in range(12):
                self.assertEqual(self.claim("IVE-22222-22222").status_code,409)
            self.assertEqual(self.claim("IVE-22222-22222").status_code,429)

    def test_direct_checkout_reservation_closes_choice(self):
        with patch.dict(os.environ, MP_PRODUCTION_SELLER_ID="123"):
            self.assertEqual(self.checkout().status_code,200)
            self.assertEqual(self.choice("generate").status_code,409)
            entry=self.case.remote.get().to_dict()
            self.assertEqual((entry["owner_id"],entry["seller_choice"]),(self.case.seller,"direct"))
            self.assertEqual(len(self.case.pix.calls),1)
            self.assertFalse(self.case.status()["active"])

    def test_replacing_claimed_code_requires_new_confirmation(self):
        code=self.issue()
        self.assertEqual(self.claim(code).status_code,200)
        first=self.view()["challenge"]
        self.case.remote.update({"choice_generated":self.now-20})
        second=self.issue()
        self.assertEqual(self.claim(second,"e").status_code,200)
        self.assertEqual(self.choice("confirm",first).status_code,409)
        self.assertEqual(self.choice("confirm",self.view()["challenge"]).status_code,200)
        self.assertEqual(self.case.remote.get().to_dict()["owner_id"],self.sellers["e"])
        self.assertFalse(self.case.pix.calls)
