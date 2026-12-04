"""Restricted pilot admission identity; never a public enrollment mechanism."""
import hashlib
import hmac
import re

def validate_enrollment_hash(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9a-f]{64}",value):
        raise RuntimeError("Explicit pilot enrollment hash required")
    return value

def enrolled_key(key, expected):
    if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key):
        return False
    return hmac.compare_digest(hashlib.sha256(key.encode("ascii")).hexdigest(),expected)

def enrolled_registration(data, expected):
    return (isinstance(data,dict) and set(data)=={"app","device_key"}
            and data["app"]=="pro" and enrolled_key(data["device_key"],expected))


def scoped_request_shape(endpoint, data, authorization):
    """Reject malformed scoped recovery requests without spending database quota.

    This is only a shape filter, not authentication. Scoped transactions must
    independently verify the current credential or the one-time recovery proof.
    """
    if endpoint == "register":
        return (isinstance(data, dict) and set(data) == {"app", "device_key"}
                and data["app"] == "pro" and isinstance(data["device_key"], str)
                and re.fullmatch(r"[0-9a-f]{64}", data["device_key"]) is not None)
    if not isinstance(authorization, str) or not re.fullmatch(r"Bearer [0-9a-f]{64}", authorization):
        return False
    if endpoint == "redeem_recovery":
        return (isinstance(data, dict) and set(data) == {"app", "mac", "recovery_code"}
                and data["app"] == "pro" and isinstance(data["mac"], str)
                and re.fullmatch(r"02(?::[0-9A-Fa-f]{2}){5}", data["mac"]) is not None
                and isinstance(data["recovery_code"], str)
                and re.fullmatch(r"[A-Za-z0-9_-]{43}", data["recovery_code"]) is not None)
    return endpoint in {"status", "trial", "claim_code", "offer", "recovery_identity", "issue_recovery"}
