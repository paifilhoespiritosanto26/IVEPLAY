"""Offline production MAC ledger proposal. No network, database writes or routes.

Call only with independently verified production payment evidence and fresh
transaction snapshots. The eventual caller must atomically check uniqueness,
account hierarchy, license state and ledger revision before committing.
"""
from mac_license_transition_preflight import (
    MacTransitionError, plan_mac_fulfillment,
)


def plan_production_mac_ledger(validated, order, receipt, device, account,
                               credits, pending_order, wallet, prior_deposit, now):
    """Prepare a single seller deposit and license transition without writes.

    Credit the provider net amount, not the gross charge. The platform's
    withdrawal fee is not collected at deposit. No withdrawal is authorized.
    """
    result = plan_mac_fulfillment(validated, order, receipt, device, account,
                                  credits, pending_order, now)
    seller = validated["seller_id"]
    payment_id = validated["payment_id"]
    if prior_deposit is not None:
        # A replay needs the committed license, credit and deposit records;
        # this first-fulfillment planner must never add another deposit.
        raise MacTransitionError("Existing deposit requires replay verification")
    if (not isinstance(wallet, dict) or wallet.get("seller_id") != seller
            or wallet.get("environment") != "production"
            or wallet.get("currency") != "BRL"):
        raise MacTransitionError("Invalid production seller wallet")
    available, reserved, revision = (wallet.get(k) for k in
                                    ("available_cents", "reserved_cents", "revision"))
    if any(type(v) is not int or v < 0 for v in (available, reserved, revision)):
        raise MacTransitionError("Invalid production wallet balances")
    evidence = result["financial_evidence"]
    net = evidence["net_cents"]
    result["seller_wallet_update"] = {
        "available_cents": available + net,
        "revision": revision + 1,
    }
    result["expected_wallet_revision"] = revision
    result["deposit"] = {
        **evidence, "environment": "production", "currency": "BRL",
        "kind": "mac_sale", "deposit_id": payment_id,
        "fulfillment_id": result["request_id"],
        "amount_cents": net, "created_at": now,
    }
    return result
