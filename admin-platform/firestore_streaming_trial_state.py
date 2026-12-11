"""Read-only supplier trial state. No trial issuance or external provider calls."""
def trial_projection(row, device, now):
    if not row:
        return {"state":"not_started","expires_at":None,"server_time":now}
    if row.get("owner_id") != device.get("owner_id") or row.get("app") != device.get("app"):
        return {"state":"unavailable","expires_at":None,"server_time":now}
    expiry=row.get("expires_at")
    if row.get("status") != "issued" or type(expiry) is not int or expiry<=0:
        return {"state":"unavailable","expires_at":None,"server_time":now}
    return {"state":"active" if expiry>now else "expired","expires_at":expiry,"server_time":now}
