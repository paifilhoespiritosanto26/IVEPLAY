"""Exercise the existing enrollment functions on simulated databases only."""
import ast
import os
from pathlib import Path
import re
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import test_premium_trial_recovery as fixture
import premium_founder_preflight as f


class FounderPreview(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Recovery()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.db, self.dest = self.case.db, self.case.dest
        self.s = "f"*32
        os.environ["IVEPLAY_PREMIUM_NEW_FOUNDER_ID"] = self.s
        self.dest.add("system", "super_admin", dict(account_id=self.s))
        self.dest.add("accounts", self.s, dict(id=self.s, role="super_admin", status="active",
                      parent_id=None, source="commercial_bootstrap_v1"))
        self.dest.add("credit_wallets", self.s, dict(account_id=self.s, balance=0))
        self.dest.add("commercial_wallets", self.s, dict(seller_id=self.s, environment="production",
                      currency="BRL", available_cents=0, reserved_cents=0, revision=0))
        self.chain = lambda db,tx,s,t: {s:db.rows["accounts",s]}
        auth = SimpleNamespace(account_chain=self.chain)
        self.enterContext(patch.dict(sys.modules, {"firestore_auth":auth}))

    def preview(self):
        return f.preview_founder(self.db, self.dest, self.case.i, self.case.k)

    def test_redacted_read_only(self):
        result = self.preview()
        self.assertEqual(self.db.modes, [True, True])
        self.assertEqual(self.dest.modes, [True])
        self.assertFalse(self.db.writes or self.dest.writes)
        self.assertEqual(result.pop("status"), "prospective_founder_checked")
        self.assertFalse(any(result.values()))

    def test_different_founder(self):
        os.environ["IVEPLAY_PREMIUM_NEW_FOUNDER_ID"] = "e"*32
        self.assertRaises(f.p.RecoveryError, self.preview)

    def test_wrong_credential_never_reads_target(self):
        self.case.k = "e"*64
        self.assertRaises(f.p.RecoveryError, self.preview)
        self.assertFalse(self.dest.modes)

    def test_frozen_founder(self):
        self.dest.rows["accounts",self.s]["status"]="blocked"
        self.assertRaises(f.p.RecoveryError,self.preview)

    def test_invalid_balance(self):
        self.dest.rows["credit_wallets",self.s]["balance"]=False
        self.assertRaises(f.p.RecoveryError,self.preview)

    def test_conflicts(self):
        for col,key,row in (("commercial_mac_pending",self.case.i,{}),
                            ("commercial_mac_customers",self.case.i,{}),
                            ("device_macs","d"*64,{"id":self.case.i}),
                            ("installations","a"*32,{})):
            self.dest.add(col,key,row)
            self.assertRaises(f.p.RecoveryError,self.preview)
            del self.dest.rows[col,key]

    def test_late_claim(self):
        def change(client,tx,s,t):
            self.db.add("audit_events","late",dict(target_id=self.case.i,action="client.claim"))
            return self.chain(client,tx,s,t)
        with patch.object(sys.modules["firestore_auth"],"account_chain",change):
            self.assertRaises(f.p.RecoveryError,self.preview)
        self.assertFalse(self.db.writes or self.dest.writes)

    def test_offline_enrollment_contract(self):
        # Only simulate a future, separately approved seller and verified customer.
        # No access to a real client, server, or payment service.
        self.preview()
        path=Path(__file__).with_name("commercial_device_enrollment.py")
        funcs=[n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef)
               and n.name in ("_plan_identity","create_records")]
        scope=dict(re=re,APPS={"premium"},EnrollmentError=ValueError,ref=f.p._ref,
                   account_chain=self.chain,digest=f.p._digest)
        exec(compile(ast.Module(body=funcs,type_ignores=[]),str(path),"exec"),scope)
        now=1800000000
        records=scope["_plan_identity"]("premium",f.p._digest(self.case.k),self.s,
                     "cus_simulated",self.case.i,self.case.m,now)
        def simulate():
            scope["create_records"](self.dest,self.dest.transaction(),records,
                                    self.dest.project,"(default)",now)
        simulate()
        device=self.dest.rows["installations",self.case.i]
        self.assertEqual((device["mac"],device["owner_id"]),(self.case.m,self.s))
        self.assertEqual(device["license_kind"],"unknown")
        self.assertIsNone(device["expires_at"])
        self.assertTrue(device["trial_restricted"])
        self.assertEqual(self.dest.rows["commercial_mac_customers",self.case.i]["seller_id"],self.s)
        self.assertRaises(ValueError,simulate)
        self.assertEqual(len(self.dest.writes),4)
        self.assertRaises(f.p.RecoveryError,self.preview)

    def test_status_preview_closes_destination_on_both_paths(self):
        from unittest.mock import Mock
        os.environ["IVEPLAY_PREMIUM_FOUNDER_PREFLIGHT_ENABLED"]="yes"
        self.dest.close=Mock()
        factory=SimpleNamespace(create_commercial_client=lambda:self.dest)
        with patch.dict(sys.modules, {"mac_commercial_client":factory}):
            self.assertEqual(self.case.preview(),"prospective_founder_checked")
            self.dest.add("commercial_mac_pending",self.case.i,{})
            self.assertRaises(f.p.RecoveryError,self.case.preview)
        self.assertEqual(self.dest.close.call_count,2)
        self.assertFalse(self.db.writes or self.dest.writes)
