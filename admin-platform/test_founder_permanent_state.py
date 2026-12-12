"""Regression checks for founder status; no Firestore, payments or network."""
import ast
import pathlib
import unittest

SOURCE = pathlib.Path(__file__).with_name("firestore_devices.py")
module = ast.parse(SOURCE.read_text(encoding="utf-8"))
function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "state")
namespace = {}
exec(compile(ast.Module(body=[function], type_ignores=[]), str(SOURCE), "exec"), namespace)
state = namespace["state"]
NOW = 1_800_000_000


def record(**updates):
    row = dict(app="pro", mac="02:AA:BB:CC:DD:EE", blocked=False,
               retired=False, recovery_pending=False, trial_started_at=None,
               expires_at=None, license_kind="founder_permanent",
               founder_authorized_at=NOW - 10,
               founder_authorization_source="admin_verified_v1")
    row.update(updates)
    return row


class FounderStatusTests(unittest.TestCase):
    def test_authorized_founder(self):
        result = state(record(), NOW)
        self.assertTrue(result["active"])
        self.assertEqual(result["license_kind"], "founder_permanent")
        self.assertIsNone(result["expires_at"])
        self.assertFalse(result["trial_available"])

    def test_reject_unauthorized_or_wrong_app(self):
        for changes in (
            {"founder_authorization_source": "self_claimed"},
            {"founder_authorized_at": None},
            {"founder_authorized_at": True},
            {"founder_authorized_at": NOW + 86400},
            {"app": "premium"},
            {"expires_at": NOW + 500},
            {"expires_at": NOW + 500, "founder_authorization_source": None},
            {"blocked": True},
            {"retired": True},
            {"recovery_pending": True},
        ):
            with self.subTest(changes=changes):
                result = state(record(**changes), NOW)
                self.assertNotEqual(result["license_kind"], "founder_permanent")
                self.assertFalse(result["active"])
                self.assertFalse(result["trial_available"])

    def test_transfer_rejects_founder_license_before_mutation(self):
        source = SOURCE.read_text(encoding="utf-8")
        tree = ast.parse(source)
        transfer = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "transfer_license")
        checks = [node for node in ast.walk(transfer) if isinstance(node, ast.Compare)
                  and any(isinstance(comp, ast.Constant) and comp.value == "founder_permanent" for comp in node.comparators)]
        self.assertTrue(checks, "Founder transfer must be explicitly rejected")
        self.assertIn("Founder license cannot be transferred", ast.get_source_segment(source, transfer))

    def test_paid_and_expired(self):
        paid = state(record(license_kind="paid", expires_at=NOW + 60), NOW)
        expired = state(record(license_kind="paid", expires_at=NOW - 60), NOW)
        self.assertTrue(paid["active"])
        self.assertFalse(expired["active"])

    def test_trial_and_unknown(self):
        trial = state(record(license_kind="trial", trial_started_at=NOW - 10,
                             expires_at=NOW + 3 * 86400 - 10), NOW)
        unknown = state(record(founder_authorization_source=None), NOW)
        self.assertEqual(trial["license_kind"], "trial")
        self.assertEqual(unknown["license_kind"], "unknown")
        self.assertFalse(unknown["active"])


if __name__ == "__main__":
    unittest.main()
