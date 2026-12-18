"""Offline transaction and rejection tests; no Firebase SDK or credentials."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import ast
import types
import textwrap

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import premium_index_check as r


class IndexCheckTests(unittest.TestCase):
    def setUp(self):
        self.ident = "a" * 32
        self.mac = "02:AA:BB:CC:DD:EE"
        self.env = {"IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID": self.ident,
                    "IVEPLAY_PREMIUM_RECOVERY_MAC": self.mac}
        self.rows = {("system", "homologation_guard"): dict(purpose="iveplay-homologation",
            project="iveplay", database="(default)", synthetic_data_only=True)}
        self.db = self.client("iveplay", self.rows)
        self.tx = Mock()

    def client(self, project, rows):
        db = Mock(project=project, _database_string=f"projects/{project}/databases/(default)")
        def doc(col, key):
            return Mock(path=(col, key), **{"get.return_value.to_dict.return_value": rows.get((col,key)),
                           "get.return_value.exists": (col,key) in rows})
        def collection(col):
            result = Mock(document=lambda key: doc(col, key))
            def where(field, op, value):
                self.assertEqual(op, "==")
                matches = [Mock(id=k, **{"to_dict.return_value": row})
                           for (c, k), row in rows.items()
                           if c == col and row.get(field) == value]
                query = Mock()
                def stream(*, transaction):
                    self.assertIs(transaction, self.tx)
                    query.limit.assert_called_once_with(2)
                    return iter(matches[:2])
                query.limit.return_value.stream.side_effect = stream
                return query
            result.where.side_effect = where
            return result
        db.collection.side_effect = collection
        return db

    def no_writes(self):
        for method in ("create", "update", "set", "delete"):
            getattr(self.tx, method).assert_not_called()

    def setup_probe(self):
        self.secret = "1"*64
        self.fingerprint = r._digest(self.secret)
        _, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[key] = self.rows[mac] = {"id": self.ident}
        self.env.update(IVEPLAY_PREMIUM_INDEX_CHECK_ENABLED="yes",
                        IVEPLAY_PREMIUM_INDEX_CHECK_UNTIL="1800000300")
        self.logger = Mock()
        self.db.transaction.return_value = self.tx

    def probe(self, ident=None, secret=None):
        cloud = types.ModuleType("google.cloud")
        cloud.firestore = types.SimpleNamespace(transactional=lambda fn: fn)
        with patch.dict(sys.modules, {"google.cloud": cloud}), \
                patch.dict(r.os.environ, self.env, clear=True), patch.object(r.time, "time", return_value=1800000000):
            r.observe_premium_status_failure(self.db, ident or self.ident, secret or self.secret, self.logger)

    def test_probe_exact_pair_only_redacted_match(self):
        self.setup_probe()
        self.probe()
        self.db.transaction.assert_called_once_with(read_only=True)
        self.logger.warning.assert_called_once_with("premium_index_check=matched_no_grant")
        self.no_writes()

    def test_probe_wrong_key_and_mac_are_silent(self):
        self.setup_probe()
        self.probe(secret="f"*64)
        self.env["IVEPLAY_PREMIUM_RECOVERY_MAC"] = "02:11:22:33:44:55"
        self.probe()
        self.logger.warning.assert_not_called()
        self.no_writes()

    def test_probe_disabled_expired_wrong_target_no_reads(self):
        self.setup_probe()
        self.probe(ident="e"*32)
        self.probe(secret="invalid")
        for name, value in (("INDEX_CHECK_ENABLED","no"), ("INDEX_CHECK_UNTIL","1800000000"),
                            ("INDEX_CHECK_UNTIL","1800000901"), ("INDEX_CHECK_UNTIL","bad"),
                            ("RECOVERY_APPLY_ENABLED","yes")):
            with patch.dict(self.env, {"IVEPLAY_PREMIUM_"+name: value}):
                self.probe()
        self.db.transaction.assert_not_called()
        self.logger.warning.assert_not_called()
        self.no_writes()

    def test_probe_refuses_existing_or_ambiguous_devices(self):
        self.setup_probe()
        for path in (("installations", self.ident), ("device_keys","0"*64),
                     ("device_macs","0"*64), (r.AUDIT, self.ident)):
            with patch.dict(self.rows, {path: {"id": self.ident}}), self.assertRaises(r.RecoveryError):
                self.probe()
        self.logger.warning.assert_not_called()
        self.no_writes()

    def test_status_handler_preserves_denial_and_success(self):
        # Exercise the actual nested view without importing Flask or Firebase.
        source = Path(r.__file__).with_name("firestore_device_surface.py").read_text()
        tree = ast.parse(source)
        view, = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name=="status"]
        devices = Mock(DeviceError=ValueError)
        app = Mock()
        local = dict(devices=devices, os=r.os, key=lambda: "1"*64, private=True,
                     scoped_trial_mac=None, original_trial_mac=None, client=self.db,
                     jsonify=lambda x:x, app=app)
        exec(textwrap.dedent(ast.get_source_segment(source, view)), local)
        error = ValueError("original rejection")
        with patch.dict(r.os.environ, {"IVEPLAY_PREMIUM_INDEX_CHECK_ENABLED":"yes"}), \
                patch.object(r, "observe_premium_status_failure", side_effect=RuntimeError("private")) as probe:
            devices.status.return_value = {"active":False}
            self.assertEqual(local["status"](self.ident), {"active":False})
            probe.assert_not_called()
            devices.status.side_effect = error
            for private in (False, True):
                local["private"] = private
                with self.assertRaises(ValueError) as caught:
                    local["status"](self.ident)
                self.assertIs(caught.exception, error)
            probe.assert_called_once_with(self.db, self.ident, "1"*64, app.logger)
            app.logger.warning.assert_called_once_with("premium_index_check=unavailable")
        self.no_writes()

