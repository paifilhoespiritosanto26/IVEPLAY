"""Simulated merchants and payments only. Firestore concurrency cases require an emulator."""
import copy
import os
import time
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import commercial_resellers
import mp_activation as service
import mp_credits
import mp_merchants
import mp_orders as mp
import test_mp_activation as fixture


class Credits(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, IVEPLAY_INBOX_PANEL_FOUNDER_ID="panel",
                              IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="founder",
                              IVEPLAY_MP_RESELLER_CHECKOUT="yes",
                              MP_PRODUCTION_SELLER_ID="555", MP_OAUTH_TOKEN_123="APP_USR-fictional")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.configure()

    def configure(self, balance=10, mode="credits", role="master_revenda"):
        if hasattr(self,"seller"):
            os.environ.pop("MP_AUTHORIZED_SELLER_"+self.seller.upper(),None)
        self.case=fixture.Activation()
        self.case.setUp()
        self.repo=self.case.repo
        self.db=self.repo.db
        expiry=max(fixture.NOW,int(time.time()))+86400 if mode=="monthly" else None
        ident="f"*32
        actor=dict(id=ident,role=role,parent_id="panel",status="active",mode=mode,created_at=1,expires_at=expiry)
        self.seller,records=commercial_resellers.plan(ident,actor,
            dict(account_id=ident,balance=0,unlimited_until=expiry),fixture.NOW)
        for name, record in records.items():
            self.db[name,self.seller]=record
        self.db["system","super_admin"]={"account_id":"founder"}
        self.case.device["owner_id"]=self.seller
        self.wallet["balance"]=balance
        os.environ["MP_AUTHORIZED_SELLER_"+self.seller.upper()]="123"

    @property
    def wallet(self):
        return self.repo.db["credit_wallets",self.seller]

    def test_single_debit_all_plans_and_apps(self):
        for app in mp.APPS:
            for months in mp.PLANS:
                with self.subTest(app=app,months=months):
                    self.configure()
                    self.case.device.update(app=app)
                    self.case.begin(months)
                    self.case.begin(months)
                    self.assertEqual(self.case.verify(),"pending")
                    self.assertEqual((self.wallet["balance"],self.wallet["mp_reserved"]),(10,1))
                    self.case.pay()
                    for _ in range(3):
                        self.assertEqual(self.case.verify(),"fulfilled")
                    self.assertEqual((self.wallet["balance"],self.wallet["mp_reserved"]),(9,0))
                    self.assertEqual(self.db["credit_wallets","founder"]["balance"],0)
                    events=[v for (name,_),v in self.db.items() if name=="credit_events"]
                    self.assertEqual(len(events),1)
                    self.assertEqual(events[0]["source_id"],self.seller)
                    self.assertEqual(events[0]["quantity"],1)
                    self.assertEqual(self.db["mp_mac_receipts",fixture.PID]["credits_debited"],1)

    def test_unlimited(self):
        for role,mode in [("chef_master","credits"),("master_revenda","monthly"),("ultra_master","monthly")]:
            self.configure(2,mode,role)
            self.case.begin()
            self.case.pay()
            self.case.verify()
            self.assertEqual(self.wallet["balance"],2)
            self.assertEqual(self.db["mp_mac_receipts",fixture.PID]["credits_debited"],0)

    def test_founder(self):
        self.case.device["owner_id"]="founder"
        self.case.begin()
        self.case.pay()
        self.case.verify()
        self.assertEqual(self.db["mp_mac_receipts",fixture.PID]["credits_debited"],0)

    def test_invalid_account_or_insufficient(self):
        for bad in (0,False,-1):
            self.configure(bad)
            self.assertRaises(mp.Unavailable,self.case.begin)
            self.assertFalse(self.case.keys)
        self.configure()
        self.wallet["account_id"]="other"
        self.assertRaises(mp.Unavailable,self.case.begin)
        self.assertFalse(self.case.keys)

    def test_last_credit(self):
        self.configure(1)
        self.case.begin()
        self.assertRaises(mp.Unavailable,mp_credits.hold,self.repo,self.repo,{"seller_id":self.seller},fixture.NOW)
        self.case.pay()
        self.case.verify()
        self.case.verify()
        self.assertEqual(self.wallet["balance"],0)

    def test_cancel_and_expire(self):
        for status in ("canceled","expired"):
            self.configure(1)
            self.case.begin()
            self.case.remote.update(status=status)
            self.assertEqual(self.case.verify(),"closed")
            self.assertEqual(self.case.verify(),"closed")
            self.assertEqual((self.wallet["balance"],self.wallet["mp_reserved"]),(1,0))
            self.assertNotIn("expires_at",self.case.device)

    def test_aborted_settlement_read_retries_database_only(self):
        from google.api_core.exceptions import Aborted
        self.configure(1)
        self.case.begin()
        self.case.pay()
        original = self.repo._run
        attempts = []
        def conflict(action):
            if action.__name__ == "settle":
                attempts.append(True)
                if len(attempts) == 1:
                    raise Aborted("Transaction lock timeout")
            return original(action)
        with patch.object(self.repo, "_run", side_effect=conflict), \
             patch.object(mp, "inspect_order", wraps=mp.inspect_order) as inspection, \
             patch("mp_sale_notice.deliver") as notice:
            self.assertEqual(self.case.verify(), "fulfilled")
            inspection.assert_called_once()
            notice.assert_called_once()
        self.assertEqual(len(attempts), 2)
        self.assertEqual((self.wallet["balance"], self.wallet["mp_reserved"]), (0, 0))
        self.assertEqual(len([key for name, key in self.db if name == "credit_events"]), 1)
        self.assertEqual(self.case.device["expires_at"], fixture.NOW + 90 * 86400)

    def test_only_wrapped_transaction_aborts_are_retried(self):
        from google.api_core.exceptions import Aborted
        self.configure(1)
        self.case.begin()
        self.case.pay()
        original = self.repo._run
        for wrapped in (False, True):
            with self.subTest(wrapped=wrapped):
                attempts = []
                def conflict(action):
                    if action.__name__ == "settle":
                        attempts.append(True)
                        if len(attempts) == 1:
                            if wrapped:
                                raise ValueError("Commit refused") from Aborted("Lock timeout")
                            raise ValueError("Invalid payment data")
                    return original(action)
                with patch.object(self.repo, "_run", side_effect=conflict):
                    if not wrapped:
                        self.assertRaisesRegex(ValueError, "Invalid payment data", self.case.verify)
                        self.assertEqual(len(attempts), 1)
                        self.assertEqual(self.wallet["balance"], 1)
                    else:
                        self.assertEqual(self.case.verify(), "fulfilled")
                        self.assertEqual(len(attempts), 2)
                        self.assertEqual(self.wallet["balance"], 0)

    def test_receipt_conflict_is_atomic(self):
        self.case.begin()
        self.case.pay()
        self.db["mp_mac_receipts",fixture.PID]={"order_id":"other"}
        before=copy.deepcopy(self.db)
        self.assertRaises(AssertionError,self.case.verify)
        self.assertEqual(self.repo.db,before)

    def test_wrong_merchant_never_charges_founder(self):
        for value in ("555","","124"):
            os.environ["MP_AUTHORIZED_SELLER_"+self.seller.upper()]=value
            self.assertRaises(mp.Unavailable,self.case.begin)
            self.assertFalse(self.case.keys)
        os.environ["MP_AUTHORIZED_SELLER_"+self.seller.upper()]="123"
        os.environ["MP_AUTHORIZED_SELLER_"+"B"*32]="123"
        self.assertRaises(mp.Unavailable,self.case.begin)

    def test_no_authorization_fallback(self):
        self.assertEqual(mp_merchants.authorized_api(self.seller,"123",mp.api).keywords,
                         {"token_key":"MP_OAUTH_TOKEN_123"})
        self.assertRaises(mp.Unavailable,mp_merchants.authorized_api,self.seller,"555",mp.api)
        os.environ["IVEPLAY_MP_RESELLER_CHECKOUT"]="no"
        self.assertRaises(mp.Unavailable,self.case.begin)

    def test_paid_renewal(self):
        self.case.device.update(license_kind="paid",expires_at=fixture.NOW+4000)
        self.case.begin()
        self.case.pay()
        self.case.verify()
        self.assertEqual(self.case.device["expires_at"],fixture.NOW+4000+90*86400)
        self.assertEqual(self.wallet["balance"],9)

    def test_refused_payment(self):
        self.case.begin()
        self.case.remote["status"]="failed"
        self.assertEqual(self.case.verify(),"pending")
        self.assertEqual(self.wallet["balance"],10)
        self.assertNotIn("expires_at",self.case.device)

        self.assertEqual(self.wallet["mp_reserved"],1)
        self.case.remote.update(status="expired",transactions={"payments":[{"status":"rejected"}]})
        self.assertEqual(self.case.verify(),"closed")
        self.assertEqual((self.wallet["balance"],self.wallet["mp_reserved"]),(10,0))

    def test_receipt_after_last_credit(self):
        self.configure(1)
        self.case.begin()
        self.case.pay()
        self.case.verify()
        self.assertEqual(self.wallet["balance"],0)
        with patch.object(self.repo,"_seller",side_effect=mp.Unavailable):
            result=service.portal(self.repo,fixture.IDENT,"session","123",fixture.NOW,self.case.api)
            self.assertEqual(result["status"],"fulfilled")
            self.assertRaises(mp.Unavailable,self.case.begin)

    @unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"),"Requires disposable emulator")
    def test_concurrent_last_hold_and_replay(self):
        from google.cloud import firestore
        client=firestore.Client(project="demo-credits-"+uuid.uuid4().hex[:10])
        self.addCleanup(client.close)
        self.configure(1)
        for (name,key),data in self.db.items():
            client.collection(name).document(key).set(data)
        self.repo.client=client
        def run(action):
            return firestore.transactional(action)(client.transaction())
        self.repo._run=run
        binding={"seller_id":self.seller,"installation_id":fixture.IDENT}
        def attempt(_):
            try:
                return run(lambda tx:mp_credits.hold(self.repo,tx,binding,fixture.NOW))
            except mp.Unavailable:
                return 0
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(attempt,range(2))),1)
        ref="iveplay-"+"1"*32
        row=dict(binding=service.snapshot(self.repo,None,fixture.IDENT,self.case.device,fixture.NOW,"123"),
                 seller="123",oid=fixture.OID,months=3,status="bound",held_credits=1)
        for name,key,value in [("mp_mac_orders",ref,row),("mp_mac_pending",fixture.IDENT,{"reference":ref}),
                               ("mp_mac_index",fixture.OID,{"reference":ref})]:
            client.collection(name).document(key).set(value)
        self.case.remote=dict(external_reference=ref,id=fixture.OID,type="online",processing_mode="manual",
                              user_id="123",currency="BRL",total_amount="5.00")
        self.case.pay()
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(list(pool.map(lambda _:self.case.verify(),range(2))),["fulfilled"]*2)
        wallet=client.collection("credit_wallets").document(self.seller).get().to_dict()
        self.assertEqual((wallet["balance"],wallet["mp_reserved"]),(0,0))
        self.assertEqual(len(list(client.collection("credit_events").stream())),1)
        self.assertEqual(client.collection("installations").document(fixture.IDENT).get().to_dict()["expires_at"],
                         fixture.NOW+90*86400)
