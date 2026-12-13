"""Connect event intake and fulfillment in a disposable emulator only.

The lookup argument is a test double, never webhook payment data. No hosted
route, live provider call, or commercial wallet writes are enabled here.
"""
from google.cloud import firestore
from firestore_auth import ref
from firestore_wallet_simulation import _guard
from mac_production_event_plan import (
    MacEventError, plan_mac_received_event, plan_mac_event_admission,
)
from mac_production_transaction_preview import rehearse_mac_fulfillment


def rehearse_received_event(client, payload, supplied_token, configured_token,
                            lookup, now):
    _guard(client)
    planned = plan_mac_received_event(payload, supplied_token, configured_token, now)
    if planned is None:
        return {"status": "ignored"}
    key, candidate = planned
    inbox_ref = ref(client, "preview_mac_inbox", key)
    pid = candidate["payment_id"]

    @firestore.transactional
    def admit(tx):
        prior = inbox_ref.get(transaction=tx).to_dict()
        action = plan_mac_event_admission(candidate, prior)
        if action == "create":
            tx.create(inbox_ref, candidate)

    admit(client.transaction())

    index = ref(client, "preview_mac_payment_index", pid).get().to_dict() or {}
    order_id = index.get("order_id")
    if not isinstance(order_id, str):
        raise MacEventError("Payment has no bound order")
    order = ref(client, "preview_mac_orders", order_id).get().to_dict() or {}
    if order.get("payment_id") != pid or order.get("environment") != "production":
        raise MacEventError("Payment binding mismatch")

    # Do not perform network I/O inside a Firestore retryable transaction.
    payment = lookup(pid)
    result = rehearse_mac_fulfillment(client, order_id, payment, now)

    @firestore.transactional
    def finish(tx):
        prior = inbox_ref.get(transaction=tx).to_dict()
        if prior is None or plan_mac_event_admission(candidate, prior) != "replay":
            raise MacEventError("Event record unavailable")
        if prior["status"] == "fulfilled":
            if (prior.get("order_id") != order_id
                    or prior.get("expires_at") != result["expires_at"]):
                raise MacEventError("Conflicting completed event")
            return
        if prior["status"] == "manual_review":
            raise MacEventError("Event requires review")
        tx.update(inbox_ref, {"status":"fulfilled", "order_id":order_id,
                              "expires_at":result["expires_at"]})

    finish(client.transaction())
    return {"status": "fulfilled", **result}
