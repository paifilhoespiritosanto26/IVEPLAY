"""Policy for NEW orders and reservations only. No entitlement or provider calls."""
import os
import re

from mac_commercial_order_draft import PLANS

CATALOG = {term: price for term, (_, price) in PLANS.items()}


def plans(device, ident):
    mode = os.getenv("IVEPLAY_PORTAL_MODE", "paused")
    if (mode not in ("premium", "public") or not isinstance(device, dict)
            or not isinstance(ident, str) or not re.fullmatch(r"[a-f0-9]{32}", ident)
            or device.get("id") != ident or device.get("blocked") is not False
            or any(device.get(k) for k in ("retired","archived_at","recovery_pending"))
            or device.get("app") not in ("original","pro","premium","ultra_hd")
            or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", str(device.get("mac","")))
            or not isinstance(device.get("owner_id"), str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", device["owner_id"])
            or device.get("license_kind") not in (None,"unknown","trial","paid")):
        return []
    if mode == "public":
        return list(CATALOG)
    if (device["app"] == "premium" and ident == os.getenv("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
            and device["mac"] == os.getenv("IVEPLAY_PREMIUM_RECOVERY_MAC")
            and re.fullmatch(r"[a-f0-9]{32}", device["owner_id"])
            and device["owner_id"] == os.getenv("IVEPLAY_PREMIUM_NEW_FOUNDER_ID")
            and device.get("license_kind") != "paid"):
        return [3]
    return []


def permits(device, ident, order):
    months, cents = order.get("plan_months"), order.get("amount_cents")
    return (type(months) is int and type(cents) is int
            and months in plans(device, ident) and cents == CATALOG[months])
