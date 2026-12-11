"""Prevent a green PRO integration build when backend imports are absent."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1] / "admin-platform"
ENTRYPOINTS = ("private_pro_hosting_entrypoint.py", "firestore_device_surface.py",
               "firestore_private_preflight.py", "firestore_devices.py")


class BackendDependencyClosure(unittest.TestCase):
    def test_local_python_imports_resolve_recursively(self):
        pending = list(ENTRYPOINTS)
        checked = set()
        missing = set()
        while pending:
            filename = pending.pop()
            if filename in checked:
                continue
            checked.add(filename)
            path = ROOT / filename
            if not path.is_file():
                missing.add(filename)
                continue
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = []
                if isinstance(node, ast.Import):
                    names = [alias.name.split(".")[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module.split(".")[0]]
                for name in names:
                    if name.startswith("firestore_") or name.startswith("private_"):
                        candidate = name + ".py"
                        if not (ROOT / candidate).is_file():
                            missing.add(candidate)
                        elif candidate not in checked:
                            pending.append(candidate)
        self.assertFalse(missing, "Missing backend modules: " + ", ".join(sorted(missing)))


if __name__ == "__main__":
    unittest.main()
