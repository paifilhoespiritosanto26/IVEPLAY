import ast
import os
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch
import premium_local_proof as proof
import test_premium_commercial_admission as fixture


class LocalProof(unittest.TestCase):
    def setUp(self):
        self.base = fixture.Admission()
        self.addCleanup(self.base.doCleanups)
        self.base.setUp()
        self.case = self.base.case
        self.directory = self.enterContext(tempfile.TemporaryDirectory()) + "/channel"
        self.enterContext(patch.object(proof,"_directory",return_value=self.directory))
        os.environ["IVEPLAY_PREMIUM_LOCAL_PROOF_ENABLED"]="yes"

    def tearDown(self):
        self.assertFalse(os.path.exists(self.directory))
        self.assertFalse(self.base.base.db.writes)

    def invoke(self, key):
        original = proof._listen
        @contextmanager
        def simulate_phone():
            with original() as listener:
                tree=ast.parse(Path(__file__).with_name("commercial_checkout_http.py").read_text())
                handler=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=="device_status")
                handler.decorator_list=[]
                repo=Mock()
                repo.read_native_status.side_effect=ValueError("denied")
                ctx=dict(os=os,repository=repo,DeviceError=ValueError,ident=lambda value:value,
                         body=lambda fields:dict(installation_id=self.case.i),
                         bearer=lambda pattern:key,jsonify=lambda row:row)
                exec(compile(ast.Module(body=[handler],type_ignores=[]),"status","exec"),ctx)
                self.assertRaisesRegex(ValueError,"denied",ctx["device_status"])
                self.assertTrue(__import__("select").select([listener],[],[],1)[0])
                yield listener
        with patch.object(proof,"_listen",simulate_phone):
            return proof.run(self.base.base.db,self.base.db,customer_id="cus_test",
                             expected_tax_id="simulated",historical_review_approved=True)

    def test_local_handoff(self):
        self.assertEqual(self.invoke(self.case.k)["status"],"admitted")
        row=self.base.db.rows["installations",self.case.i]
        self.assertEqual(row["mac"],self.case.m)
        self.assertEqual(row["owner_id"],self.base.base.s)
        self.assertEqual(row["license_kind"],"unknown")
        self.assertNotIn(self.case.k,str(self.base.db.rows))
        self.assertFalse(proof.forward(self.case.i,self.case.k))

    def test_wrong_key(self):
        self.assertRaises(proof.p.RecoveryError,self.invoke,"c"*64)
        self.base.verify.assert_not_called()
        self.assertFalse(self.base.db.writes)

    def test_scope(self):
        with proof._listen():
            for flag,value in (("IVEPLAY_PREMIUM_LOCAL_PROOF_ENABLED","no"),
                               ("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED","yes"),
                               ("IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED","yes"),
                               ("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID","e"*32)):
                with patch.dict(os.environ,{flag:value}):
                    self.assertFalse(proof.forward(self.case.i,self.case.k))
            os.chmod(self.directory,0o755)
            self.assertFalse(proof.forward(self.case.i,self.case.k))

    def test_expired(self):
        with proof._listen() as listener:
            self.assertRaises(proof.p.RecoveryError,proof._receive,listener,self.case.i,1800000000)

    def test_payload_excludes_secret(self):
        with proof._listen() as listener:
            self.assertTrue(proof.forward(self.case.i,self.case.k))
            payload=os.read(listener,97)
            self.assertNotIn(self.case.k.encode(),payload)
            self.assertEqual(payload,(self.case.i+proof.p._digest(self.case.k)).encode())

    def test_timeout_cleans_up(self):
        with patch.object(proof.select,"select",return_value=([],[],[])):
            with self.assertRaises(proof.p.RecoveryError):
                with proof._listen() as listener:
                    proof._receive(listener,self.case.i,1800000300)
        self.assertFalse(self.base.db.writes)

    def test_duplicate_messages_fail_closed(self):
        with proof._listen() as listener:
            self.assertTrue(proof.forward(self.case.i,self.case.k))
            self.assertTrue(proof.forward(self.case.i,self.case.k))
            self.assertRaises(proof.p.RecoveryError,proof._receive,listener,self.case.i,1800000300)
        self.assertFalse(self.base.db.writes)
