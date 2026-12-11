"""Secret-safe read-only readiness checks."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

p = Path(__file__).resolve().parents[1] / "admin-platform/pro_render_readiness.py"
spec = importlib.util.spec_from_file_location("pro_render_readiness", p)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class ReadinessTests(unittest.TestCase):
    def test_missing_configuration_fails_closed(self):
        result = mod.check({}, "/nonexistent/iveplay-secret.json")
        self.assertFalse(result["ready_for_live_firebase_preflight"])
        self.assertEqual(result["service_account_file"], "missing")

    def test_all_flags_and_secret_file_pass_without_network(self):
        env = dict(mod.REQUIRED)
        env["IVEPLAY_PRIVATE_PRO_KEY_HASH"] = "not-a-real-secret"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dummy.json"
            path.write_text("{}")
            result = mod.check(env, path)
            self.assertTrue(result["ready_for_live_firebase_preflight"])
            self.assertNotIn("not-a-real-secret", str(result))

    def test_recovery_identity_blocks_readiness(self):
        env = dict(mod.REQUIRED)
        env.update(IVEPLAY_PRIVATE_PRO_KEY_HASH="fake",
                   IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID="forbidden")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dummy.json"
            path.write_text("{}")
            result = mod.check(env, path)
            self.assertFalse(result["ready_for_live_firebase_preflight"])
            self.assertEqual(result["forbidden"]["IVEPLAY_PRIVATE_PRO_RECOVERY_INSTALLATION_ID"], "forbidden")

if __name__ == "__main__":
    unittest.main()
