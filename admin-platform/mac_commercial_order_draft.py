"""Pure commercial MAC order draft; no provider calls, writes or route exposure.

Use only after authenticating the installation and reading its seller and
customer from the commercial database. A future transaction must recheck the
snapshots, account hierarchy, credit balance and uniqueness of pending orders.
"""
import re
from mac_license_transition_preflight import MacTransitionError, price_table

PLANS = price_table(None)


def draft_commercial_order(*, order_id, installation_id, device, seller_id,
                           customer_id, plan_months, now, pending_order=None, pricing_version=None):
    def matches(value, pattern):
        return isinstance(value, str) and re.fullmatch(pattern, value) is not None

    if (not matches(order_id, r"[a-f0-9]{64}")
            or not matches(installation_id, r"[a-f0-9]{32}")
            or not matches(seller_id, r"[A-Za-z0-9_-]{1,128}")
            or not matches(customer_id, r"cus_[A-Za-z0-9_-]{1,100}")
            or customer_id.startswith("cus_fixture_")
            or type(plan_months) is not int or plan_months not in PLANS
            or type(now) is not int or now <= 0):
        raise MacTransitionError("Invalid commercial checkout input")
    if pending_order is not None:
        raise MacTransitionError("Existing order requires reconciliation")
    if (not isinstance(device, dict) or device.get("owner_id") != seller_id
            or device.get("blocked") is not False
            or any(device.get(k) for k in ("retired", "archived_at", "recovery_pending"))
            or device.get("app") not in ("original", "pro", "premium", "ultra_hd")
            or device.get("license_kind") not in (None, "unknown", "trial", "paid")
            or not matches(device.get("key_hash"), r"[a-f0-9]{64}")
            or not matches(device.get("mac"), r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")):
        raise MacTransitionError("Device unavailable for commercial checkout")
    expiry, start = device.get("expires_at"), device.get("trial_started_at")
    if (expiry is not None and (type(expiry) is not int or expiry < 0)
            or start is not None and (type(start) is not int or not 0 < start <= now)
            or device.get("license_kind") is None and (expiry is not None or start is not None)):
        raise MacTransitionError("Invalid license state")
    days, cents = price_table(pricing_version)[plan_months]
    return {
        **({"pricing_version": pricing_version} if pricing_version else {}),
        "order_id": order_id, "installation_id": installation_id,
        "seller_id": seller_id, "customer_id": customer_id,
        "environment": "production", "currency": "BRL", "billing_type": "PIX",
        "external_reference": "iveplay-mac-" + order_id,
        "plan_months": plan_months, "duration_days": days, "amount_cents": cents,
        "operation": "renewal" if device.get("license_kind") == "paid" else "activation",
        "app": device["app"], "mac": device["mac"], "key_hash": device["key_hash"],
        "license_expires_at": expiry, "created_at": now,
        "status": "draft",
    }
