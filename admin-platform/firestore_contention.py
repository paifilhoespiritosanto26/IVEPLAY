"""A bounded retry for idempotent DB-only operations using fresh transactions."""
import secrets
import time

from google.api_core.exceptions import Aborted


def retry_conflict(operation):
    # Reads may raise Aborted directly. After failed commit attempts the SDK
    # raises ValueError chained from Aborted. Never retry a validation error.
    try:
        return operation()
    except (Aborted, ValueError) as exc:
        if not isinstance(exc, Aborted) and not isinstance(exc.__cause__, Aborted):
            raise
    # Separate clients that repeatedly collide on the same lock.
    time.sleep(0.1 + secrets.randbelow(200) / 1000)
    return operation()
