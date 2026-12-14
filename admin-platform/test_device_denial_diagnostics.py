"""Offline regression checks for privacy-preserving device denial diagnostics."""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).with_name("firestore_device_surface.py")


class DeviceDenialDiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        cls.handlers = [node for node in ast.walk(tree)
                        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and node.name in ("invalid", "admission")]

    def test_handlers_exist(self):
        self.assertEqual({node.name for node in self.handlers}, {"invalid", "admission"})

    def test_fixed_reason_codes_only(self):
        invalid = next(node for node in self.handlers if node.name == "invalid")
        constants = {node.value for node in ast.walk(invalid)
                     if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        for reason in ("missing_bearer", "invalid_key_shape",
                       "invalid_installation_shape", "credential_mismatch",
                       "other_invalid_operation"):
            self.assertIn(reason, constants)
        self.assertIn("Invalid operation", constants)
        self.assertNotIn("device_key", constants)
        self.assertNotIn("key_hash", constants)

    def test_recovery_scope_has_fixed_reasons(self):
        admission = next(node for node in self.handlers if node.name == "admission")
        constants = {node.value for node in ast.walk(admission)
                     if isinstance(node, ast.Constant) and isinstance(node.value, str)}
        self.assertTrue(any("recovery_scope_mismatch" in value for value in constants))
        self.assertTrue(any("recovery_request_shape" in value for value in constants))


if __name__ == "__main__":
    unittest.main()
