"""Pure transaction planning for a single MAC PIX fulfillment.

The output is a proposed write set, not a database commit. A caller must verify
the payment independently, reread all records in ONE Firestore transaction,
check account permissions and credits, and commit atomically.
"""
from mac_pix_payment_validation import MacPaymentValidationError
from mac_pix_fulfillment_preflight import plan_mac_fulfillment


def plan_mac_pix_transaction(*, receipt, order, binding, device, payment_index,
                             prior_event, wallet, account, account_eligible, now):
    if type(now) is not int or now <= 0:
        raise MacPaymentValidationError("Invalid transaction time")
    if account_eligible is not True:
        raise MacPaymentValidationError("Inactive seller")
    if wallet is not None and not isinstance(wallet, dict):
        raise MacPaymentValidationError("Invalid wallet")
    intent = plan_mac_fulfillment(
        receipt=receipt, order=order, binding=binding, device=device,
        payment_index=payment_index, prior_event=prior_event)
    if intent["replayed"]:
        # Replay support needs a separate fulfilled-order validator. Fail closed
        # until the Firestore transaction implementation provides that proof.
        raise MacPaymentValidationError("Replay requires committed fulfillment verification")
    if (order.get("status") != "bound" or
            device.get("license_kind") not in ("trial", "paid") or
            type(device.get("expires_at")) is not int):
        raise MacPaymentValidationError("Device state invalid")
    if (not isinstance(account, dict) or account.get("status") != "active"
            or account.get("role") not in ("super_admin", "chef_master", "ultra_master", "master_revenda")
            or account.get("blocked") is True):
        raise MacPaymentValidationError("Seller account unavailable")
    role = account["role"]
    wallet = wallet or {}
    unlimited = (role in ("super_admin", "chef_master")
                 or (type(wallet.get("unlimited_until")) is int
                     and wallet["unlimited_until"] > now))
    balance = wallet.get("balance")
    if not unlimited and (type(balance) is not int or balance < 1):
        raise MacPaymentValidationError("Insufficient credits")
    expiry = max(now, device["expires_at"]) + intent["duration_days"] * 86400
    event = {
        "order_id": intent["order_id"], "payment_id": intent["payment_id"],
        "installation_id": intent["installation_id"],
        "seller_id": intent["seller_id"],
        "plan_months": intent["plan_months"],
        "amount_cents": intent["amount_cents"],
        "expires_at": expiry, "created_at": now,
    }
    return {
        "replayed": False, "payment_id": intent["payment_id"],
        "expires_at": expiry,
        "writes": {
            "device": {"expires_at": expiry, "license_kind": "paid",
                       "last_plan_months": intent["plan_months"]},
            "wallet": {} if unlimited else {"balance": balance - 1},
            "order": {"status": "fulfilled", "fulfillment_id": intent["payment_id"]},
            "event": event,
        },
    }
