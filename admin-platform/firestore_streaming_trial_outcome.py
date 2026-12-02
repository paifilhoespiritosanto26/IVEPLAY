"""Pure trial outcome transitions, not connected to production issuance."""

def outcome_patch(row, request_id, outcome, now, expires_at=None):
    if not isinstance(request_id, str) or not request_id or row.get("request_id") != request_id:
        raise PermissionError("Trial request mismatch")
    if type(now) is not int or now < 0:
        raise ValueError("Invalid timestamp")
    if outcome not in ("issued", "failed", "uncertain"):
        raise ValueError("Invalid outcome")
    if outcome == "issued":
        if type(expires_at) is not int or expires_at <= now:
            raise ValueError("Invalid supplier expiry")
    elif expires_at is not None:
        raise ValueError("Unexpected expiry")
    current = row.get("status")
    if current == outcome:
        if row.get("expires_at") != expires_at:
            raise ValueError("Conflicting duplicate outcome")
        return {}
    if current != "pending":
        raise ValueError("Trial requires manual reconciliation")
    return {"status": outcome, "expires_at": expires_at, "updated_at": now}
