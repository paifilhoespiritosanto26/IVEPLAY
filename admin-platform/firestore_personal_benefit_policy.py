"""Pure policy for approved personal-use licenses; no grants or financial writes."""
from firestore_permissions import FOUNDER, ROLES

APPS = frozenset({"original", "pro", "ultra_hd", "premium"})

def personal_allowance(role, app, founder_limits=None):
    if role not in ROLES or app not in APPS:
        raise ValueError("Invalid role or application")
    if role == FOUNDER:
        return None  # Unlimited, not a numeric credit balance.
    limits = {} if founder_limits is None else founder_limits
    limit = limits.get(role, {}).get(app, 1)
    if type(limit) is not int or not 0 <= limit <= 1000:
        raise ValueError("Invalid founder-configured allowance")
    return limit
