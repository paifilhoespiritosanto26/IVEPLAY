"""Offline structural regression checks for seller claim safety."""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).with_name("firestore_devices.py")


class PairingSafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
        cls.claim = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "claim")
        cls.claim_code = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "claim_code")

    def test_claim_denies_ineligible_installations(self):
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), self.claim)
        for condition in ('row.get("retired")', 'row.get("archived_at")', 'row.get("recovery_pending")'):
            with self.subTest(condition=condition):
                self.assertIn(condition, source)

    def test_claim_requires_temporary_proof(self):
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), self.claim)
        self.assertIn('proof["expires_at"]<=t', source)
        self.assertIn('hmac.compare_digest(proof["code_hash"],digest(code))', source)

    def test_claim_uses_authenticated_seller_and_audit(self):
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), self.claim)
        self.assertIn("session_actor(client,tx,token,t)", source)
        self.assertIn('tx.update(doc,{"owner_id":actor_id})', source)
        self.assertIn('"action":"client.claim"', source)

    def test_registration_without_referral_does_not_invent_seller(self):
        source = SOURCE.read_text(encoding="utf-8")
        register = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "register")
        body = ast.get_source_segment(source, register)
        self.assertIn("if referral_code is not None else None", body)
        self.assertIn("owner_id=seller['seller_id'] if seller else None", body)

    def test_hosted_claim_code_is_explicitly_guarded(self):
        source = Path(__file__).with_name("firestore_device_surface.py").read_text(encoding="utf-8")
        self.assertIn("devices.claim_code(client, ident, secret, hosted=registration_only)", source)
        self.assertIn('IVEPLAY_HOSTED_MAC_PAIRING_ENABLED', SOURCE.read_text(encoding="utf-8"))

    def test_claim_code_requires_device_auth(self):
        source = ast.get_source_segment(SOURCE.read_text(encoding="utf-8"), self.claim_code)
        self.assertIn("authenticated_device(client,tx,ident,key)", source)
        self.assertIn('{"code_hash":digest(code),"expires_at":t+600}', source)


if __name__ == "__main__":
    unittest.main()
