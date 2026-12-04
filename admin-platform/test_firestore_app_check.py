import unittest
from unittest.mock import Mock
from firestore_app_check import AppCheckDenied, verify_enrollment_token


class AppCheckTests(unittest.TestCase):
    app_id = "1:123456:android:abcdef1234"
    token = "header.payload.signature"

    def test_valid_token_is_consumed(self):
        verifier = Mock(return_value={"sub": self.app_id, "already_consumed": False})
        self.assertTrue(verify_enrollment_token(self.token, self.app_id, verifier))
        verifier.assert_called_once_with(self.token, consume=True)

    def test_invalid_claims_fail_closed(self):
        for claims in (
            None, {}, {"sub": self.app_id},
            {"sub": self.app_id, "already_consumed": True},
            {"sub": self.app_id, "already_consumed": 0},
            {"sub": "1:123456:android:1234", "already_consumed": False},
        ):
            with self.subTest(claims=claims):
                with self.assertRaises(AppCheckDenied):
                    verify_enrollment_token(self.token, self.app_id, Mock(return_value=claims))

    def test_malformed_tokens_do_not_call_verifier(self):
        verifier = Mock()
        for token in (None, "", "abc", "a.b.", "a.b.c d", "a"*4096+".b.c"):
            with self.subTest(token_type=type(token).__name__):
                with self.assertRaises(AppCheckDenied):
                    verify_enrollment_token(token, self.app_id, verifier)
        verifier.assert_not_called()

    def test_verification_outage_denies_enrollment(self):
        verifier = Mock(side_effect=TimeoutError("private diagnostic"))
        with self.assertRaisesRegex(AppCheckDenied, "^App verification unavailable$"):
            verify_enrollment_token(self.token, self.app_id, verifier)

    def test_invalid_configuration_denies_enrollment(self):
        verifier = Mock()
        for app_id in (None, "", "project-id", "1:123:web:abcdef"):
            with self.assertRaises(RuntimeError):
                verify_enrollment_token(self.token, app_id, verifier)
        verifier.assert_not_called()
