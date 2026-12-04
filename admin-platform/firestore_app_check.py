"""App Check admission helper; not enabled on the existing private pilot.

App attestation is not proof of license ownership or persistent device identity.
The caller must retain independent device authentication and enrollment quotas.
"""
import re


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
    except Exception:
        raise AppCheckDenied("App verification unavailable") from None
    if not isinstance(claims, dict) or claims.get("sub") != expected_app_id or claims.get("already_consumed") is not False:
        raise AppCheckDenied("App verification rejected")
    return True
