"""No network or real SDK. Exercise enrollment, status and checkout together."""
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import test_premium_founder_preflight as fixture
import premium_commercial_admission as admission


class Admission(unittest.TestCase):
    def setUp(self):
        base = fixture.FounderPreview()
        self.addCleanup(base.doCleanups)
        base.setUp()
        self.base, self.case, self.db = base, base.case, base.dest
        # Support SDK reads both inside and outside a transaction.
        collection = self.db.collection
        def compatible(name):
            col = collection(name)
            document = col.document
            def ref(key):
                doc = document(key)
                read = doc.get
                doc.get = lambda transaction=None, **kw: read(transaction, **kw)
                return doc
            col.document = ref
            return col
        self.db.collection = compatible
        self.verify = Mock(return_value="cus_test")
        auth = sys.modules["firestore_auth"]
        auth.ref = admission.p._ref
        auth.session_actor = auth.username_key = None
        auth.AuthError = ValueError
        modules = dict(firestore_referrals=SimpleNamespace(resolve_in_transaction=None, ReferralError=ValueError),
                       commercial_customer_verification=SimpleNamespace(verify_customer=self.verify),
                       )
        self.enterContext(patch.dict(sys.modules, modules))
        for mod in ("commercial_device_enrollment","firestore_devices","commercial_browser_handoff",
                    "mac_commercial_checkout_repository"):
            sys.modules.pop(mod, None)
        os.environ.update(IVEPLAY_PREMIUM_TRIAL_RECOVERY_MODE="commercial_admission",
                          IVEPLAY_COMMERCIAL_MAC_ENABLED="yes",
                          IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT="production",
                          IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT=self.db.project,
                          IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE="(default)",
                          IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED="yes",
                          IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED="yes",
                          IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED="yes")

    def run_admission(self, review=True):
        return admission.admit(self.base.db,self.db,self.case.i,self.case.k,
            customer_id="cus_test",expected_tax_id="simulated",historical_review_approved=review)

    def tearDown(self):
        self.assertFalse(self.base.db.writes)

    def test_checkout(self):
        from commercial_browser_handoff import CommercialBrowserRepository, MacTransitionError
        result=self.run_admission()
        self.assertFalse(result["active"] or result["payment_created"])
        self.assertEqual(len(self.db.writes),5)
        self.assertRaises(admission.p.RecoveryError,self.run_admission)
        self.assertEqual(self.verify.call_count,1)
        os.environ["IVEPLAY_COMMERCIAL_CHECKOUT_ENABLED"]="yes"
        original=self.db.transaction
        def transaction(read_only=False):
            tx=original(read_only)
            tx.set=lambda ref,row:self.db.add(*ref.path,row)
            tx.delete=lambda ref:self.db.rows.pop(ref.path)
            return tx
        self.db.transaction=transaction
        repo=CommercialBrowserRepository(self.db)
        i,k=self.case.i,self.case.k
        state=repo.read_native_status(i,k)
        self.assertEqual((state["mac"],state["app"]),(self.case.m,"premium"))
        self.assertFalse(state["active"] or state["trial_available"] or state["blocked"])
        ticket=repo.issue_ticket(i,k)["ticket"]
        session=repo.redeem_ticket(ticket)
        self.assertRaises(MacTransitionError,repo.redeem_ticket,ticket)
        # Internal legacy draft fixture only. Public Asaas checkout is retired.
        with patch.dict(os.environ,IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID=self.base.s):
            order=repo.stage(i,session["checkout_token"],3,now=1800000000)
        self.assertEqual((order["amount_cents"],order["status"]),(579,"draft"))
        row=self.db.rows["commercial_mac_orders",order["order_id"]]
        self.assertEqual((row["seller_id"],row["mac"],row["app"]),(self.base.s,self.case.m,"premium"))
        self.assertNotIn("payment_id",row)

    def test_review(self):
        self.assertRaises(admission.p.RecoveryError,self.run_admission,False)
        self.verify.assert_not_called()
        self.assertFalse(self.db.writes)

    def test_wrong_key(self):
        self.case.k="e"*64
        self.assertRaises(admission.p.RecoveryError,self.run_admission)
        self.verify.assert_not_called()
        self.assertFalse(self.db.writes)

    def test_closed(self):
        for flag,value in (("IVEPLAY_PREMIUM_TRIAL_RECOVERY_MODE","preview"),
                           ("IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL","1800000000"),
                           ("IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED","no"),
                           ("IVEPLAY_PREMIUM_NEW_FOUNDER_ID","c"*32)):
            with patch.dict(os.environ,{flag:value}):
                self.assertRaises(admission.p.RecoveryError,self.run_admission)
        self.verify.assert_not_called()
        self.assertFalse(self.db.writes)

    def test_customer_mismatch(self):
        self.verify.return_value="cus_other"
        self.assertRaises(admission.p.RecoveryError,self.run_admission)
        self.assertFalse(self.db.writes)

    def test_inflight_conflict(self):
        def changed(*args):
            self.db.add("commercial_mac_pending",self.case.i,{"order_id":"existing"})
            return "cus_test"
        self.verify.side_effect=changed
        self.assertRaises(admission.p.RecoveryError,self.run_admission)
        self.assertFalse(self.db.writes)

    def test_runtime_and_database_isolation(self):
        for flag,value in (("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED","yes"),
                           ("IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED","yes"),
                           ("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED","yes"),
                           ("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT","wrong-project"),
                           ("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT","sandbox")):
            with patch.dict(os.environ,{flag:value}):
                self.assertRaises(RuntimeError,self.run_admission)
        self.verify.assert_not_called()
        self.assertFalse(self.db.writes)

    def test_source_changes_during_verification(self):
        def changed(*args):
            self.base.db.add("installations",self.case.i,{"blocked":True})
            return "cus_test"
        self.verify.side_effect=changed
        self.assertRaises(admission.p.RecoveryError,self.run_admission)
        self.assertFalse(self.db.writes)
