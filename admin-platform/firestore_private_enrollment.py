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
