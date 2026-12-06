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
