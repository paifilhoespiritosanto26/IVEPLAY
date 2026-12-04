"""App Check admission helper; not enabled on the existing private pilot.

App attestation is not proof of license ownership or persistent device identity.
The caller must retain independent device authentication and enrollment quotas.
"""
import re
import logging

logger = logging.getLogger(__name__)


class AppCheckDenied(Exception):
    pass


def verify_enrollment_token(token, expected_app_id, verify):
    """Verify a limited-use token and reject wrong apps and consumed tokens.

    verify is a trusted server-side adapter to Firebase Admin App Check.
    No credentials or token contents are logged or returned.
    """
    if not isinstance(expected_app_id, str) or not re.fullmatch(r"1:[0-9]+:android:[0-9a-f]+", expected_app_id):
        raise RuntimeError("Expected Firebase Android app ID required")
    if not isinstance(token, str) or not 1 <= len(token) <= 4096 or not re.fullmatch(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+", token):
        raise AppCheckDenied("App verification required")
    try:
        claims = verify(token, consume=True)
    except Exception as exc:
        # Record only the exception type, never tokens, claims or exception text.
        logger.warning("App Check verification failed: %s", type(exc).__name__)
        raise AppCheckDenied("App verification unavailable") from None
    if not isinstance(claims, dict):
        logger.warning("App Check rejected: invalid claims structure")
        raise AppCheckDenied("App verification rejected")
    if claims.get("sub") != expected_app_id:
        logger.warning("App Check rejected: application mismatch")
        raise AppCheckDenied("App verification rejected")
    if claims.get("already_consumed") is not False:
        logger.warning("App Check rejected: %s", "token already consumed" if claims.get("already_consumed") is True else "missing or invalid consumption result")
        raise AppCheckDenied("App verification rejected")
    return True


def firebase_enrollment_verifier(firebase_app, expected_app_id):
    """Bind verification to an explicitly initialized IVEPLAY Firebase app.

    The SDK is imported lazily; the current pilot does not need Firebase Admin.
    Only limited-use tokens may be passed to the returned verifier.
    """
    if getattr(firebase_app, "project_id", None) != "iveplay":
        raise RuntimeError("Unexpected Firebase project")
    if not isinstance(expected_app_id, str) or not re.fullmatch(r"1:[0-9]+:android:[0-9a-f]+", expected_app_id):
        raise RuntimeError("Expected Firebase Android app ID required")
    from firebase_admin import app_check

    def verify(token):
        return verify_enrollment_token(
            token, expected_app_id,
            lambda value, *, consume: app_check.verify_token(value, app=firebase_app, consume=consume),
        )
    return verify
