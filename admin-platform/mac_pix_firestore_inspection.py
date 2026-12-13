"""Firestore transaction read adapter for MAC PIX verification.

Intentionally read-only. Production activation is NOT connected. The caller
must authenticate the server-side request and independently fetch/verify the
Asaas payment before invoking this adapter. Never accept a client receipt.
"""
from google.cloud import firestore
from mac_pix_transaction_plan import plan_mac_pix_transaction
from mac_pix_committed_replay import verify_committed_mac_fulfillment
from mac_pix_payment_validation import MacPaymentValidationError


def inspect_mac_pix_transaction(client, *, receipt, account_eligible, now):
    """Read the complete payment/device/wallet snapshot atomically; no writes."""
    if not isinstance(receipt, dict) or receipt.get("environment") != "production":
        raise MacPaymentValidationError("Production receipt required")
    oid, pid, iid, seller = (receipt.get(k) for k in (
        "order_id", "payment_id", "installation_id", "seller_id"))
    if not all(isinstance(v, str) and v for v in (oid, pid, iid, seller)):
        raise MacPaymentValidationError("Invalid receipt identity")
    refs = {
        "order": client.collection("activation_checkout_orders").document(oid),
        "binding": client.collection("private_asaas_mac_orders").document(oid),
        "device": client.collection("installations").document(iid),
        "payment_index": client.collection("private_asaas_mac_payment_ids").document(pid),
        "event": client.collection("mac_pix_fulfillment_events").document(pid),
        "wallet": client.collection("credit_wallets").document(seller),
    }
    @firestore.transactional
    def inspect(tx):
        rows = {name: ref.get(transaction=tx).to_dict()
                for name, ref in refs.items()}
        if rows["event"] is not None:
            return verify_committed_mac_fulfillment(
                receipt=receipt, order=rows["order"], binding=rows["binding"],
                device=rows["device"], payment_index=rows["payment_index"],
                event=rows["event"])
        return plan_mac_pix_transaction(
            receipt=receipt, order=rows["order"], binding=rows["binding"],
            device=rows["device"], payment_index=rows["payment_index"],
            prior_event=None, wallet=rows["wallet"],
            account_eligible=account_eligible, now=now)
    return inspect(client.transaction())
