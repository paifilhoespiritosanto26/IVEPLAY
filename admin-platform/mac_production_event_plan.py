"""Offline production MAC webhook admission plan; no HTTP routes or writes.

Webhook data identifies a candidate payment only. An independent Asaas
lookup and an atomic fulfillment are mandatory before access or wallet credit.
"""
import hashlib
import hmac
import re


class MacEventError(ValueError):
    pass


def plan_mac_received_event(payload, supplied_token, configured_token, now):
    """Normalize an authenticated candidate without trusting amounts or status."""
    if (not isinstance(configured_token, str)
            or not 32 <= len(configured_token) <= 255
            or any(c.isspace() for c in configured_token)
            or configured_token.startswith("$aact_")
            or not isinstance(supplied_token, str)
            or not 1 <= len(supplied_token) <= 255
            or not hmac.compare_digest(supplied_token.encode("utf-8"),
                                       configured_token.encode("utf-8"))):
        raise MacEventError("Webhook authorization failed")
    if not isinstance(payload, dict) or type(now) is not int or now <= 0:
        raise MacEventError("Invalid event")
    event_id, event = payload.get("id"), payload.get("event")
    if (not isinstance(event_id, str) or not re.fullmatch(r"[A-Za-z0-9_&-]{1,200}", event_id)
            or not isinstance(event, str) or not re.fullmatch(r"[A-Z_]{1,100}", event)):
        raise MacEventError("Invalid event identity")
    if event != "PAYMENT_RECEIVED":
        return None
    payment = payload.get("payment")
    if not isinstance(payment, dict):
        raise MacEventError("Invalid payment")
    pid = payment.get("id")
    if (not isinstance(pid, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", pid)
            or pid.startswith("pay_fixture_")):
        raise MacEventError("Invalid payment identity")
    key = hashlib.sha256(("mac-production-event:"+event_id).encode()).hexdigest()
    return key, {"event_id":event_id, "event":event, "payment_id":pid,
                 "environment":"production", "status":"pending_verification",
                 "received_at":now}


def plan_mac_event_admission(candidate, prior):
    """Decide whether the transaction should create an inbox record or replay."""
    if not isinstance(candidate, dict) or candidate.get("status") != "pending_verification":
        raise MacEventError("Invalid candidate")
    if prior is None:
        return "create"
    fields = ("event_id", "event", "payment_id", "environment")
    if not isinstance(prior, dict) or any(prior.get(k) != candidate.get(k) for k in fields):
        raise MacEventError("Conflicting event identity")
    if prior.get("status") not in ("pending_verification", "verified", "fulfilled", "manual_review"):
        raise MacEventError("Invalid existing event state")
    return "replay"
