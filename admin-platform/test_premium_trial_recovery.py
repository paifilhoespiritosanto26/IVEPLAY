"""Offline only. Exercise the real history checks with a fake Firestore."""
import ast
import os
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import premium_trial_recovery as r


class DB:
    def __init__(self, commercial=False):
        self.project = "iveplay-fbbac" if commercial else "iveplay"
        self._database_string = "projects/" + self.project + "/databases/(default)"
        self.rows, self.writes, self.modes = {}, [], []
        self.add("system", "commercial_guard" if commercial else "homologation_guard",
                 dict(purpose="iveplay-commercial" if commercial else "iveplay-homologation",
                      project=self.project, database="(default)", synthetic_data_only=not commercial))

    def add(self, name, key, data):
        self.rows[name, key] = data

    def transaction(self, read_only=False):
        self.modes.append(read_only)
        def create(ref, row):
            assert not read_only and ref.path not in self.rows
            self.writes.append(ref.path)
            self.add(*ref.path, row)
        return SimpleNamespace(create=create)

    def collection(self, name):
        def doc(key):
            def get(transaction, **kwargs):
                data = self.rows.get((name, key))
                t = datetime.fromtimestamp(1700000000, timezone.utc)
                return SimpleNamespace(id=key, exists=data is not None, to_dict=lambda: data,
                                       create_time=t, update_time=t)
            return SimpleNamespace(path=(name, key), get=get)
        def where(field, op, value):
            assert op == "=="
            q = SimpleNamespace()
            q.select = lambda fields: q
            q.limit = lambda n: SimpleNamespace(stream=lambda transaction: [
                doc(k).get(transaction) for (c,k),v in self.rows.items()
                if c == name and v.get(field) == value][:n])
            return q
        return SimpleNamespace(document=doc, where=where)


class Recovery(unittest.TestCase):
    def setUp(self):
        self.db, self.dest = DB(), DB(True)
        self.i, self.m, self.k = "a"*32, "02:11:22:33:44:55", "b"*64
        for col, key in r.p._identity_refs(self.i, self.m, r.p._digest(self.k))[1:]:
            self.db.add(col, key, {"id": self.i})
        self.db.add("system", "clean_install_premium_trial_v1",
                    dict(installation_id=self.i, started_at=1700000000, expires_at=1700259200))
        self.db.add("registration_hint_index", "c"*64,
                    dict(app="premium", trial_started_at=1700000000, trial_expires_at=1700259200))
        self.mode = "IVEPLAY_PREMIUM_TRIAL_RECOVERY_MODE"
        env = {self.mode:"preview", "IVEPLAY_PREMIUM_RECOVERY_MAC":self.m,
               "IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID":self.i,
               "IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL":"1800000300"}
        cloud = SimpleNamespace(firestore=SimpleNamespace(transactional=lambda f:f))
        for context in (patch.dict(os.environ, env, clear=True),
                        patch.dict(sys.modules, {"google.cloud":cloud}),
                        patch.object(r.time, "time", return_value=1800000000)):
            context.start()
            self.addCleanup(context.stop)

    def preview(self):
        return r.preview(self.db, self.i, self.k)

    def apply(self):
        os.environ[self.mode] = "quarantine"
        return r.quarantine(self.db, self.dest, self.i, self.k)

    def test_no_preview_writes(self):
        self.assertEqual(self.preview(), "matched_expired_trial_no_grant")
        self.assertEqual(self.db.modes, [True])
        self.assertFalse(self.db.writes)

    def test_wrong_key(self):
        self.assertRaises(r.p.RecoveryError, r.preview, self.db, self.i, "d"*64)

    def test_other_installation(self):
        self.assertRaises(r.p.RecoveryError, r.preview, self.db, "d"*32, self.k)

    def test_expired_or_long_window(self):
        for until in ("1800000000","1800000901",""):
            os.environ["IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL"] = until
            self.assertRaises(r.p.RecoveryError, self.preview)
        self.assertFalse(self.db.modes)

    def test_preview_cannot_apply(self):
        self.assertRaises(r.p.RecoveryError, r.quarantine, self.db, self.dest, self.i, self.k)
        self.assertFalse(self.db.modes or self.dest.modes)

    def test_quarantine_and_replay(self):
        before = self.db.rows.copy()
        self.assertEqual(self.apply(), "quarantined_no_grant")
        self.assertEqual(self.db.writes, [("installations", self.i), (r.p.AUDIT, self.i)])
        self.assertEqual(self.dest.modes, [True])
        self.assertFalse(self.dest.writes)
        row = self.db.rows["installations", self.i]
        self.assertEqual((row["mac"],row["id"],row["owner_id"]), (self.m,self.i,None))
        self.assertEqual((row["trial_started_at"],row["expires_at"]), (1700000000,1700259200))
        self.assertTrue(row["blocked"] and row["recovery_pending"] and row["trial_restricted"])
        self.assertNotIn(self.k, str(self.db.rows))
        for k,v in before.items():
            self.assertEqual(self.db.rows[k],v)
        self.assertRaises(r.p.RecoveryError, self.apply)
        self.assertEqual(len(self.db.writes), 2)

    def test_commercial_collision(self):
        self.dest.add("installations", "other", {"mac":self.m})
        self.assertRaises(r.p.RecoveryError, self.apply)
        self.assertFalse(self.db.writes)

    def test_history_conflicts(self):
        for name, data in (("audit_events", {"target_id":self.i}),
                           ("private_asaas_mac_receipts", {"installation_id":self.i}),
                           ("registration_hint_index", {"trial_started_at":1700000000}),
                           ("device_keys", {"id":self.i}),
                           ("verified_list_bindings", {"id":self.i})):
            with self.subTest(name=name):
                self.db.add(name, "e"*64, data)
                self.assertRaises(r.p.RecoveryError, self.apply)
                del self.db.rows[name, "e"*64]
                self.assertFalse(self.db.writes)

    def test_unexpired(self):
        os.environ["IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL"] = "1700000400"
        with patch.object(r.time,"time",return_value=1700000300):
            self.assertRaises(r.p.RecoveryError, self.apply)

    def test_http_only_previews(self):
        tree = ast.parse(Path(__file__).with_name("firestore_device_surface.py").read_text())
        imports = [a.name for n in ast.walk(tree) if isinstance(n,ast.ImportFrom)
                   and n.module=="premium_trial_recovery" for a in n.names]
        self.assertEqual(imports, ["preview"])

    def test_status_preserves_rejection_and_redacts_errors(self):
        from unittest.mock import Mock
        tree = ast.parse(Path(__file__).with_name("firestore_device_surface.py").read_text())
        status = next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=="status")
        read_status = next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=="read_status")
        status.decorator_list = []
        app = Mock()
        devices = SimpleNamespace(DeviceError=ValueError, MissingInstallation=LookupError, status=Mock(side_effect=ValueError("denied")))
        scope = dict(app=app, customer_service=lambda:False, devices=devices, key=lambda:self.k, client=self.db,
                     os=os, private=True, scoped_trial_mac=None, original_trial_mac=None,
                     jsonify=lambda x:x)
        exec(compile(ast.Module(body=[read_status,status],type_ignores=[]),"status","exec"),scope)
        self.assertRaisesRegex(ValueError,"denied",scope["status"],self.i)
        self.assertEqual(self.db.modes,[True])
        with patch.object(r,"preview",side_effect=RuntimeError(self.k)):
            self.assertRaisesRegex(ValueError,"denied",scope["status"],self.i)
        self.assertNotIn(self.k,str(app.logger.mock_calls))
        self.assertNotIn(self.i,str(app.logger.mock_calls))
        self.assertFalse(self.db.writes)
        os.environ[self.mode]="quarantine"
        self.assertRaisesRegex(ValueError,"denied",scope["status"],self.i)
        self.assertEqual(self.db.modes,[True])
        devices.status=Mock(return_value={"active":True})
        self.assertEqual(scope["status"](self.i),{"active":True})
        self.assertEqual(self.db.modes,[True])

    def test_expired_http_diagnostic_is_silent(self):
        from unittest.mock import Mock
        tree = ast.parse(Path(__file__).with_name("firestore_device_surface.py").read_text())
        status = next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=="status")
        read_status = next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=="read_status")
        status.decorator_list = []
        app = Mock()
        devices = SimpleNamespace(DeviceError=ValueError, MissingInstallation=LookupError, status=Mock(side_effect=ValueError("denied")))
        scope = dict(app=app, customer_service=lambda:False, devices=devices, key=lambda:self.k, client=self.db,
                     os=os, private=True, scoped_trial_mac=None, original_trial_mac=None,
                     jsonify=lambda x:x)
        exec(compile(ast.Module(body=[read_status,status],type_ignores=[]),"status","exec"),scope)
        for expiry in ("", "1800000000", "1800000901", "not-a-time"):
            os.environ["IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL"]=expiry
            self.assertRaisesRegex(ValueError,"denied",scope["status"],self.i)
        self.assertFalse(app.logger.mock_calls or self.db.modes)
