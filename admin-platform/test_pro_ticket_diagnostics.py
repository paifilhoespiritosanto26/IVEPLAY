"""Offline checks for bounded activation-ticket diagnostic categories."""
import ast
from pathlib import Path
import unittest

SURFACE = Path(__file__).with_name("firestore_device_surface.py")


class TicketDiagnosticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = ast.parse(SURFACE.read_text(encoding="utf-8"))
        cls.ticket = next(
            node for node in ast.walk(cls.tree)
            if isinstance(node, ast.FunctionDef) and node.name == "activation_ticket"
        )

    def test_device_error_is_logged_and_reraised(self):
        handlers = [
            h for h in ast.walk(self.ticket)
            if isinstance(h, ast.ExceptHandler)
            and isinstance(h.type, ast.Attribute)
            and h.type.attr == "DeviceError"
        ]
        self.assertEqual(len(handlers), 1)
        handler = handlers[0]
        self.assertTrue(any(isinstance(n, ast.Raise) and n.exc is None for n in handler.body))
        calls = [
            n for n in ast.walk(handler) if isinstance(n, ast.Call)
            and isinstance(n.func, ast.Attribute) and n.func.attr == "warning"
        ]
        self.assertEqual(len(calls), 1)

    def test_log_message_has_only_bounded_category(self):
        handler = next(
            h for h in ast.walk(self.ticket)
            if isinstance(h, ast.ExceptHandler)
            and isinstance(h.type, ast.Attribute) and h.type.attr == "DeviceError"
        )
        warning = next(
            n for n in ast.walk(handler)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "warning"
        )
        self.assertEqual(len(warning.args), 2)
        self.assertEqual(ast.literal_eval(warning.args[0]), "activation-ticket denied: category=%s")
        self.assertIsInstance(warning.args[1], ast.Name)
        self.assertEqual(warning.args[1].id, "category")
        literals = {
            n.value for n in ast.walk(handler)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
        }
        self.assertTrue({
            "seller_missing", "commercial_eligibility", "invalid_plan",
            "device_auth", "other_device_rejection",
        }.issubset(literals))

    def test_malformed_body_logs_fixed_category(self):
        source = ast.get_source_segment(SURFACE.read_text(encoding="utf-8"), self.ticket)
        self.assertIn('app.logger.warning("activation-ticket denied: category=invalid_request_shape")', source)
        self.assertIn('raise ValueError("Invalid request")', source)

    def test_public_handler_remains_generic(self):
        handlers = [
            n for n in ast.walk(self.tree)
            if isinstance(n, ast.FunctionDef) and n.name == "invalid"
        ]
        self.assertEqual(len(handlers), 1)
        source = ast.get_source_segment(SURFACE.read_text(encoding="utf-8"), handlers[0])
        self.assertIn('error="Invalid operation"', source)


if __name__ == "__main__":
    unittest.main()
