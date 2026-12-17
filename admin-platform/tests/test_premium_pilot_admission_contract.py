"""Offline regression checks for guarded PREMIUM pilot admission (no credentials/Firestore)."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def function(tree, name):
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


class PremiumPilotContractTests(unittest.TestCase):
    def test_existing_pro_defaults_are_preserved(self):
        for filename, name in (
            ("commercial_pilot_identity.py", "_read_verified_identity"),
            ("commercial_device_enrollment.py", "admit_verified_pilot"),
        ):
            node = function(ast.parse((ROOT / filename).read_text()), name)
            self.assertEqual(node.args.kwonlyargs[-1].arg, "app")
            self.assertEqual(node.args.kw_defaults[-1].value, "pro")

    def test_premium_requires_explicit_separate_authorization(self):
        source = (ROOT / "commercial_device_enrollment.py").read_text()
        self.assertGreaterEqual(source.count('IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED'), 2)
        self.assertIn('if app not in ("pro", "premium"):', source)
        self.assertIn('records=_plan_identity(app,hashed,seller,customer,ident,verified_mac,now)', source)
        self.assertIn('first!=_read_verified_identity(source,mac,app=app)', source)
        self.assertIn('create_records(client,tx,records,project,database,now)', source)

    def test_existing_mac_and_app_scoped_indexes(self):
        source = (ROOT / "commercial_pilot_identity.py").read_text()
        self.assertIn('IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID', source)
        self.assertIn('row.get("app") != app', source)
        self.assertIn('digest(app+":"+hashed)', source)
        self.assertIn('digest(app+":"+mac)', source)
        self.assertIn('return (ident,mac,hashed)', source)

    def test_operator_only_premium_command(self):
        source = (ROOT / "commercial_pilot_identity.py").read_text()
        self.assertIn('sys.argv[1:]==["--admit-premium"]', source)
        self.assertIn('VINCULAR PREMIUM SEM LICENCA', source)
        self.assertIn('expected_tax_id=tax, app="premium"', source)
        self.assertIn('"IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED"', source)

    def test_admission_does_not_call_new_identity_generator(self):
        source = (ROOT / "commercial_device_enrollment.py").read_text()
        node = function(ast.parse(source), "admit_verified_pilot")
        calls = [n.func.id for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
        self.assertNotIn("enroll_device", calls)
        self.assertNotIn("uuid4", calls)
        self.assertNotIn("token_bytes", calls)


if __name__ == "__main__":
    unittest.main()
