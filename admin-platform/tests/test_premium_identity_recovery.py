"""Offline transaction and rejection tests; no Firebase SDK or credentials."""
import sys
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import ast
import types
import textwrap

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import premium_identity_recovery as r


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.ident = "a" * 32
        self.owner = "b" * 32
        self.fingerprint = "c" * 64
        self.mac = "02:AA:BB:CC:DD:EE"
        self.now = 1000
        self.env = {"IVEPLAY_PREMIUM_RECOVERY_ENABLED": "yes",
                    "IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID": self.ident,
                    "IVEPLAY_PREMIUM_RECOVERY_MAC": self.mac}
        self.rows = {
            ("system", "homologation_guard"): dict(purpose="iveplay-homologation",
                project="iveplay", database="(default)", synthetic_data_only=True),
            ("system", "super_admin"): {"account_id": self.owner},
            ("accounts", self.owner): dict(id=self.owner, role="super_admin",
                status="active", parent_id=None),
            (r.ANCHORS, self.ident): dict(installation_id=self.ident, app="premium",
                mac=self.mac, key_hash=self.fingerprint, owner_id=self.owner,
                verified_by=self.owner, source="verified_enrollment_backup_v1",
                status="approved", prior_license_kind="unknown", prior_expires_at=None,
                prior_trial_started_at=None, no_pending_obligations=True,
                evidence_sha256="d"*64, approved_at=900, approval_expires_at=1100),
        }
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

    def run_recovery(self, **overrides):
        args = dict(ident=self.ident, mac=self.mac, fingerprint=self.fingerprint,
                    now=self.now, apply=False, env=self.env)
        args.update(overrides)
        return r._private_transaction(self.db, self.tx, **args)

    def no_writes(self):
        for method in ("create", "update", "set", "delete"):
            getattr(self.tx, method).assert_not_called()

    def authorize_apply(self):
        self.env.update(IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED="yes")
        for k in ("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED",
                  "IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED",
                  "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED",
                  "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED"):
            self.env[k] = "no"

    def test_dry_run_no_writes(self):
        self.assertEqual(self.run_recovery()["writes"], 0)
        self.no_writes()

    def test_missing_anchor_fails_closed(self):
        del self.rows[r.ANCHORS, self.ident]
        with self.assertRaises(r.RecoveryError):
            self.run_recovery()
        self.no_writes()

    def test_wrong_fingerprint(self):
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(fingerprint="e"*64)
        self.no_writes()

    def test_wrong_mac_or_scope(self):
        for args in (dict(mac="02:AA:BB:CC:DD:EF"), dict(ident="f"*32), dict(env={})):
            with self.assertRaises(r.RecoveryError):
                self.run_recovery(**args)
        self.no_writes()

    def test_expired_or_consumed_anchor(self):
        a = self.rows[r.ANCHORS, self.ident]
        for field, value in (("approval_expires_at", 999), ("status", "consumed")):
            old = a[field]
            a[field] = value
            with self.assertRaises(r.RecoveryError):
                self.run_recovery()
            a[field] = old
        self.no_writes()

    def test_paid_or_pending_history_not_overwritten(self):
        a = self.rows[r.ANCHORS, self.ident]
        for field, value in (("prior_license_kind", "paid"), ("prior_trial_started_at", 1),
                             ("prior_expires_at", 9999), ("no_pending_obligations", False)):
            old = a[field]
            a[field] = value
            with self.assertRaises(r.RecoveryError):
                self.run_recovery()
            a[field] = old
        self.no_writes()

    def test_wrong_founder(self):
        self.rows["accounts", self.owner]["status"] = "blocked"
        with self.assertRaises(r.RecoveryError):
            self.run_recovery()
        self.no_writes()

    def test_all_identity_collisions_refused(self):
        for path in r._identity_refs(self.ident, self.mac, self.fingerprint) + ((r.AUDIT, self.ident),):
            self.rows[path] = {}
            with self.assertRaises(r.RecoveryError):
                self.run_recovery()
            del self.rows[path]
        self.no_writes()

    def test_exact_private_mac_pointer_is_preserved(self):
        installation, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[mac] = {"id": self.ident}
        self.assertEqual(self.run_recovery()["writes"], 0)
        self.no_writes()
        self.authorize_apply()
        result = self.run_recovery(apply=True)
        self.assertEqual(result["writes"], 4)
        self.assertFalse(result["license_granted"])
        self.assertEqual([c.args[0].path for c in self.tx.create.call_args_list],
                         [installation, key, (r.AUDIT, self.ident)])
        self.assertEqual([c.args[0].path for c in self.tx.update.call_args_list],
                         [(r.ANCHORS, self.ident)])
        self.tx.set.assert_not_called()
        self.tx.delete.assert_not_called()

    def test_ambiguous_or_conflicting_mac_pointer_is_rejected(self):
        mac = r._identity_refs(self.ident, self.mac, self.fingerprint)[2]
        self.authorize_apply()
        for row in ({"id": self.ident[:4]}, {"id": self.ident[:-1] + "f"},
                    {"id": self.ident, "blocked": True}, {"id": None}):
            self.rows[mac] = row
            with self.assertRaises(r.RecoveryError):
                self.run_recovery(apply=True)
        self.no_writes()

    def test_mac_pointer_cannot_replace_evidence(self):
        self.rows[r._identity_refs(self.ident, self.mac, self.fingerprint)[2]] = {"id": self.ident}
        del self.rows[r.ANCHORS, self.ident]
        with self.assertRaises(r.RecoveryError):
            self.run_recovery()
        self.no_writes()

    def test_matching_mac_does_not_permit_other_existing_records(self):
        installation, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[key] = self.rows[mac] = {"id": self.ident}
        for path in (installation, (r.AUDIT, self.ident)):
            self.rows[path] = {"id": self.ident}
            with self.assertRaises(r.RecoveryError):
                self.run_recovery()
            del self.rows[path]
        self.no_writes()

    def test_matching_pair_is_preserved_without_entitlement(self):
        installation, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[key] = self.rows[mac] = {"id": self.ident}
        self.assertEqual(self.run_recovery()["writes"], 0)
        self.no_writes()
        self.authorize_apply()
        result = self.run_recovery(apply=True)
        self.assertEqual(result["writes"], 3)
        self.assertFalse(result["license_granted"])
        self.assertEqual([c.args[0].path for c in self.tx.create.call_args_list],
                         [installation, (r.AUDIT, self.ident)])
        self.assertEqual([c.args[0].path for c in self.tx.update.call_args_list],
                         [(r.ANCHORS, self.ident)])
        self.tx.set.assert_not_called()
        self.tx.delete.assert_not_called()

    def test_key_alone_requires_review(self):
        _, key, _ = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[key] = {"id": self.ident}
        with self.assertRaises(r.RecoveryError):
            self.run_recovery()
        self.no_writes()

    def test_pair_requires_exact_records(self):
        _, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.authorize_apply()
        for path in (key, mac):
            self.rows[key] = self.rows[mac] = {"id": self.ident}
            for row in ({"id": self.ident[:-1] + "e"}, {"id": self.ident[:4]},
                        {"id": self.ident, "revoked": True}, {}):
                self.rows[path] = row
                with self.assertRaises(r.RecoveryError):
                    self.run_recovery(apply=True)
        self.no_writes()

    def test_pair_cannot_replace_verified_backup(self):
        _, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[key] = self.rows[mac] = {"id": self.ident}
        self.authorize_apply()
        self.rows[r.ANCHORS, self.ident]["key_hash"] = "e" * 64
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        del self.rows[r.ANCHORS, self.ident]
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        self.no_writes()

    def test_apply_requires_separate_approval_and_isolation(self):
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        self.authorize_apply()
        for k in ("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED", "IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED",
                  "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED", "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED"):
            self.env[k] = "yes"
            with self.assertRaises(r.RecoveryError):
                self.run_recovery(apply=True)
            self.env[k] = "no"
        self.no_writes()

    def test_simulated_apply_preserves_identity_without_entitlement(self):
        self.authorize_apply()
        result = self.run_recovery(apply=True)
        self.assertEqual(result["writes"], 5)
        self.assertFalse(result["license_granted"])
        self.assertEqual(self.tx.create.call_count, 4)
        row = self.tx.create.call_args_list[0].args[1]
        self.assertEqual((row["id"], row["mac"], row["key_hash"]), (self.ident, self.mac, self.fingerprint))
        self.assertEqual(row["app"], "premium")
        self.assertEqual(row["owner_id"], self.owner)
        self.assertEqual(row["license_kind"], "unknown")
        self.assertIsNone(row["expires_at"])
        self.assertIsNone(row["trial_started_at"])
        self.assertTrue(row["trial_restricted"])
        self.assertEqual(self.tx.update.call_args.args[1]["status"], "consumed")
        self.tx.delete.assert_not_called()

    def test_commercial_boundary_and_collision_check_read_only(self):
        rows = {("system", "commercial_guard"): dict(purpose="iveplay-commercial",
            project="iveplay-fbbac", database="(default)", synthetic_data_only=False)}
        db = self.client("iveplay-fbbac", rows)
        r._commercial_check(db, self.tx, self.ident, self.mac, self.fingerprint)
        for path in r._identity_refs(self.ident, self.mac, self.fingerprint) + (
                ("commercial_mac_customers", self.ident), ("commercial_mac_pending", self.ident)):
            rows[path] = {"id": self.ident}
            with self.assertRaises(r.RecoveryError):
                r._commercial_check(db, self.tx, self.ident, self.mac, self.fingerprint)
            del rows[path]
        with self.assertRaises(r.RecoveryError):
            r._commercial_check(self.db, self.tx, self.ident, self.mac, self.fingerprint)
        self.no_writes()

    def history(self):
        return r._inspect_history(self.db, self.tx, ident=self.ident, mac=self.mac, env=self.env)

    def history_fixture(self):
        self.env["IVEPLAY_PREMIUM_HISTORY_CHECK_ENABLED"] = "yes"
        _, key, mac = r._identity_refs(self.ident, self.mac, self.fingerprint)
        self.rows[key] = self.rows[mac] = {"id": self.ident}
        self.rows["activation_portal_pending", self.ident] = {"ticket_hash": "f"*64}
        self.rows["activation_portal_tickets", "f"*64] = dict(
            installation_id=self.ident, key_hash=self.fingerprint, expires_at=1)
        self.rows["activation_order_pending", self.ident] = {"order_id": "e"*64}
        self.rows["activation_checkout_orders", "e"*64] = dict(
            installation_id=self.ident, key_hash=self.fingerprint, mac=self.mac, app="premium")

    def test_history_redacted_read_only(self):
        self.history_fixture()
        self.assertEqual(self.history(), dict(matching_references=2, writes=0, key_index_present=True,
                         recovery_authorized=False, license_granted=False))
        self.no_writes()

    def test_history_no_pointers(self):
        self.history_fixture()
        del self.rows["activation_checkout_orders", "e"*64]
        for col in ("activation_portal_pending", "activation_order_pending"):
            del self.rows[col, self.ident]
        self.assertEqual(self.history()["matching_references"], 0)
        self.no_writes()

    def test_history_rejects_stale_or_mismatched_records(self):
        self.history_fixture()
        for path in list(self.rows):
            if path[0].startswith(("activation_", "device_")):
                previous = self.rows[path]
                self.rows[path] = {}
                with self.assertRaises(r.RecoveryError):
                    self.history()
                self.rows[path] = previous
        self.rows["activation_checkout_orders", "e"*64]["mac"] = "02:00:00:00:00:00"
        with self.assertRaises(r.RecoveryError):
            self.history()
        self.no_writes()

    def test_history_rejects_two_distinct_keys(self):
        self.history_fixture()
        self.rows["activation_portal_tickets", "f"*64]["key_hash"] = "d"*64
        self.rows["device_keys", r._digest("premium:"+"d"*64)] = {"id": self.ident}
        with self.assertRaises(r.RecoveryError):
            self.history()
        self.no_writes()

    def test_history_disabled_by_default(self):
        with self.assertRaises(r.RecoveryError):
            self.history()
        self.db.collection.assert_not_called()
        self.no_writes()

    def test_pending_order_blocks_simulated_apply(self):
        self.history_fixture()
        self.authorize_apply()
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        self.no_writes()

    def test_order_without_pointer_remains_visible_and_blocks_recovery(self):
        self.history_fixture()
        del self.rows["activation_order_pending", self.ident]
        del self.rows["activation_portal_pending", self.ident]
        self.assertEqual(self.history()["matching_references"], 1)
        self.authorize_apply()
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        self.no_writes()

    def test_multiple_orders_require_review(self):
        self.history_fixture()
        self.rows["activation_checkout_orders", "a"*64] = {"installation_id": self.ident}
        with self.assertRaises(r.RecoveryError):
            self.history()
        self.no_writes()

    def test_conflicting_reverse_indexes_block_recovery(self):
        self.authorize_apply()
        for col in ("device_keys", "device_macs"):
            self.rows[col, "0"*64] = {"id": self.ident}
            with self.assertRaises(r.RecoveryError):
                self.run_recovery(apply=True)
            del self.rows[col, "0"*64]
        self.no_writes()

    def test_revoked_second_key_blocks_history(self):
        self.history_fixture()
        self.rows["device_keys", "0"*64] = {"id": self.ident, "revoked": True}
        with self.assertRaises(r.RecoveryError):
            self.history()
        self.no_writes()

    def test_unrelated_orders_do_not_block_review(self):
        self.rows["activation_checkout_orders", "b"*64] = {"installation_id": "c"*32}
        self.assertEqual(self.run_recovery()["writes"], 0)
        self.no_writes()

    def test_commercial_reverse_collision_blocks_recovery(self):
        rows = {("system", "commercial_guard"): dict(purpose="iveplay-commercial",
            project="iveplay-fbbac", database="(default)", synthetic_data_only=False),
            ("device_keys", "0"*64): {"id": self.ident}}
        with self.assertRaises(r.RecoveryError):
            r._commercial_check(self.client("iveplay-fbbac", rows), self.tx,
                                self.ident, self.mac, self.fingerprint)
        self.no_writes()

    def test_orphan_pair_is_a_lead_only(self):
        self.history_fixture()
        for path in list(self.rows):
            if path[0].startswith("activation_") or path[0] == r.ANCHORS:
                del self.rows[path]
        self.assertEqual(self.history(), dict(matching_references=0,
            key_index_present=True, writes=0, recovery_authorized=False, license_granted=False))
        self.authorize_apply()
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        self.no_writes()

    def test_orphan_pair_ambiguous_even_without_ticket(self):
        self.history_fixture()
        for path in list(self.rows):
            if path[0].startswith("activation_"):
                del self.rows[path]
        for col in ("device_keys", "device_macs"):
            self.rows[col, "0"*64] = {"id": self.ident}
            with self.assertRaises(r.RecoveryError):
                self.history()
            del self.rows[col, "0"*64]
        self.no_writes()

    def test_mac_reused_under_different_id(self):
        self.authorize_apply()
        for col in ("installations", "activation_checkout_orders", "private_asaas_mac_orders"):
            with self.subTest(collection=col):
                self.rows[col, "9"*32] = dict(installation_id="9"*32, mac=self.mac)
                with self.assertRaises(r.RecoveryError):
                    self.run_recovery(apply=True)
                del self.rows[col, "9"*32]
        self.no_writes()

    def test_private_payment_without_pointer(self):
        self.authorize_apply()
        self.rows["private_asaas_mac_orders", "1"*64] = dict(installation_id=self.ident)
        with self.assertRaises(r.RecoveryError):
            self.run_recovery(apply=True)
        self.no_writes()

    def test_commercial_installation_missing_index(self):
        rows = {("system", "commercial_guard"): dict(purpose="iveplay-commercial",
            project="iveplay-fbbac", database="(default)", synthetic_data_only=False),
            ("installations", "9"*32): dict(mac=self.mac)}
        with self.assertRaises(r.RecoveryError):
            r._commercial_check(self.client("iveplay-fbbac", rows), self.tx,
                                self.ident, self.mac, self.fingerprint)
        self.no_writes()

    def setup_probe(self):
        self.secret = "1"*64
        self.fingerprint = r._digest(self.secret)
        self.history_fixture()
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
        del self.rows[r.ANCHORS, self.ident]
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

    def test_wrong_private_boundary(self):
        self.rows["system", "commercial_guard"] = {}
        with self.assertRaises(r.RecoveryError):
            self.run_recovery()
        self.no_writes()


if __name__ == "__main__":
    unittest.main()
