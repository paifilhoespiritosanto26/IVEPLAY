"""Local attachment metadata policy; no upload, storage or network access."""
from pathlib import PurePath

# Conservative initial limits, subject to storage and abuse review.
ALLOWED_TYPES = {
    ".jpg": ("image/jpeg", 5 * 1024 * 1024),
    ".jpeg": ("image/jpeg", 5 * 1024 * 1024),
    ".png": ("image/png", 5 * 1024 * 1024),
    ".pdf": ("application/pdf", 5 * 1024 * 1024),
    ".mp4": ("video/mp4", 10 * 1024 * 1024),
}

def validate_metadata(filename, mime, size):
    """Validate metadata only. Actual content must be independently inspected."""
    if not isinstance(filename, str) or not 1 <= len(filename) <= 120:
        raise ValueError("Invalid filename")
    if any(ord(c) < 32 or ord(c) == 127 for c in filename):
        raise ValueError("Invalid filename")
    if "/" in filename or chr(92) in filename or filename.startswith("."):
        raise ValueError("Invalid filename")
    suffix = PurePath(filename).suffix.lower()
    rule = ALLOWED_TYPES.get(suffix)
    if rule is None or mime != rule[0]:
        raise ValueError("Unsupported attachment type")
    if type(size) is not int or not 1 <= size <= rule[1]:
        raise ValueError("Invalid attachment size")
    return {"filename": filename, "mime": mime, "size": size}

def validate_content(filename, mime, payload):
    """Preliminary signature check, not a malware scan or full format parser."""
    if not isinstance(payload, bytes):
        raise ValueError("Invalid attachment content")
    metadata = validate_metadata(filename, mime, len(payload))
    if mime == "image/jpeg":
        valid = len(payload) >= 4 and payload.startswith(bytes.fromhex("ffd8ff")) and payload.endswith(bytes.fromhex("ffd9"))
    elif mime == "image/png":
        valid = len(payload) >= 33 and payload.startswith(bytes.fromhex("89504e470d0a1a0a0000000d49484452")) and payload.endswith(bytes.fromhex("0000000049454e44ae426082"))
    elif mime == "application/pdf":
        valid = payload.startswith(b"%PDF-") and payload.rstrip().endswith(b"%%EOF")
    elif mime == "video/mp4":
        box_size = int.from_bytes(payload[:4], "big")
        valid = len(payload) >= 16 and payload[4:8] == b"ftyp" and 16 <= box_size <= len(payload) and box_size % 4 == 0
    else:
        valid = False
    if not valid:
        raise ValueError("Attachment signature mismatch")
    return metadata
