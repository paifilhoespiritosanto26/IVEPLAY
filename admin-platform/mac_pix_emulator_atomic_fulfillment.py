"""Atomic MAC PIX write adapter, deliberately disabled for live production.

Requires caller to independently verify payment with Asaas, authorize seller,
and obtain a trusted Firestore snapshot. The emulator guard prevents any live
wallet debit or license grant while integration tests are developed.
"""
from firestore_wallet_simulation import _guard
from mac_pix_payment_validation import MacPaymentValidationError
from mac_pix_transaction_plan import plan_mac_pix_transaction
from google.cloud import firestore


def fulfill_mac_pix_emulator_only(client, *, receipt, account_eligible, now):
    _guard(client)  # Raises unless a disposable demo-* Firestore emulator.
    if account_eligible is not True or type(now) is not int or now <= 0:
        raise MacPaymentValidationError("Authorized seller and valid time required")
    if not isinstance(receipt, dict) or receipt.get("environment") != "production" or receipt.get("verified") is not True:
        raise MacPaymentValidationError("Production-shaped receipt required")
    oid, pid, iid, seller = (receipt.get(k) for k in
                             ("order_id", "payment_id", "installation_id", "seller_id"))
    import re
    if (not isinstance(oid, str) or not re.fullmatch(r"[a-f0-9]{64}", oid)
            or not isinstance(pid, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", pid)
            or not isinstance(iid, str) or not re.fullmatch(r"[a-f0-9]{32}", iid)
            or not isinstance(seller, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller)):
        raise MacPaymentValidationError("Invalid fulfillment identity")
    refs = {
        "order": client.collection("activation_checkout_orders").document(oid),
        "binding": client.collection("private_asaas_mac_orders").document(oid),
        "device": client.collection("installations").document(iid),
        "payment_index": client.collection("private_asaas_mac_payment_ids").document(pid),
        "event": client.collection("mac_pix_fulfillment_events").document(pid),
        "wallet": client.collection("credit_wallets").document(seller),
        "seller": client.collection("accounts").document(seller),
    }

    @firestore.transactional
    def commit(tx):
        rows = {key: ref.get(transaction=tx).to_dict()
                for key, ref in refs.items()}
        if (not isinstance(rows["seller"], dict)
                or rows["seller"].get("role") not in ("super_admin", "chef_master", "ultra_master", "master_revenda")
                or rows["seller"].get("blocked") is True
                or rows["seller"].get("status") != "active"):
            raise MacPaymentValidationError("Seller disabled inside transaction")
        if rows["event"] is not None:
            raise MacPaymentValidationError("Payment already fulfilled; no second debit")
        planned = plan_mac_pix_transaction(
            receipt=receipt, order=rows["order"], binding=rows["binding"],
            device=rows["device"], payment_index=rows["payment_index"],
            prior_event=None, wallet=rows["wallet"], account=rows["seller"],
            account_eligible=account_eligible, now=now)
        writes = planned["writes"]
        if writes["wallet"]:
            tx.update(refs["wallet"], writes["wallet"])
        tx.update(refs["device"], writes["device"])
        tx.update(refs["order"], writes["order"])
        tx.create(refs["event"], writes["event"])
        return {"ok": True, "expires_at": planned["expires_at"],
                "replayed": False}

    return commit(client.transaction())
