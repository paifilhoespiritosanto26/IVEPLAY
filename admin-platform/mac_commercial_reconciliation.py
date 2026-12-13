"""Commercial payment verification worker, not scheduled or mounted.

Independently verify a bound order with Asaas. Record evidence only; no
license, credit or wallet mutation. Fulfillment must recheck evidence and
order state in its own transaction.
"""
import hashlib
import os
import re
import time
from google.cloud import firestore
from asaas_payment_reconciliation import retrieve_commercial_mac_payment
from mac_commercial_preflight import verify_commercial_configuration
from mac_license_transition_preflight import MacTransitionError, validate_mac_provider_payment


def reconcile_commercial_mac_event(client, key):
    project, database = verify_commercial_configuration(os.environ, client)
    if os.environ.get("IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED") != "yes":
        return {"status": "disabled"}
    if not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{64}", key):
        raise ValueError("Invalid event key")
    event_ref = client.collection("commercial_mac_inbox").document(key)
    event = event_ref.get().to_dict() or {}
    pid, eid = event.get("payment_id"), event.get("event_id")
    if (event.get("environment") != "production"
            or event.get("event") != "PAYMENT_RECEIVED"
            or not isinstance(eid, str)
            or hashlib.sha256(("mac-production-event:"+eid).encode()).hexdigest() != key
            or not isinstance(pid, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", pid)
            or pid.startswith("pay_fixture_")):
        return {"status": "unmatched"}
    if event.get("status") != "pending_verification":
        return {"status": "unchanged"}
    index_ref = client.collection("commercial_mac_payment_index").document(pid)
    index = index_ref.get().to_dict() or {}
    order_id = index.get("order_id")
    if not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{64}", order_id):
        return {"status": "unmatched"}
    order_ref = client.collection("commercial_mac_orders").document(order_id)
    order = order_ref.get().to_dict() or {}
    if (order.get("order_id") != order_id or order.get("payment_id") != pid
            or order.get("environment") != "production"
            or order.get("status") not in ("payment_bound", "fulfilled")):
        return {"status": "unmatched"}
    payment = retrieve_commercial_mac_payment(pid)
    try:
        _, receipt = validate_mac_provider_payment(payment, order)
    except MacTransitionError:
        return {"status": "not_verified"}
    evidence_ref = client.collection("commercial_mac_verified_evidence").document(pid)

    @firestore.transactional
    def finalize(tx):
        marker = client.collection("system").document("commercial_guard").get(transaction=tx).to_dict()
        synthetic = client.collection("system").document("homologation_guard").get(transaction=tx)
        if marker != {"purpose":"iveplay-commercial","project":project,
                      "database":database,"synthetic_data_only":False} or synthetic.exists:
            raise RuntimeError("Commercial guard changed")
        if (event_ref.get(transaction=tx).to_dict() != event
                or index_ref.get(transaction=tx).to_dict() != index
                or order_ref.get(transaction=tx).to_dict() != order):
            return {"status": "changed_retry"}
        prior = evidence_ref.get(transaction=tx).to_dict()
        if prior is not None:
            if (any(type(prior.get(k)) is not type(v) or prior.get(k) != v
                    for k,v in receipt.items())
                    or type(prior.get("verified_at")) is not int or prior["verified_at"] <= 0):
                return {"status": "manual_review"}
        else:
            if order["status"] == "fulfilled":
                return {"status": "manual_review"}
            tx.create(evidence_ref, dict(receipt, verified_at=int(time.time())))
        tx.update(event_ref, {"status":"verified","order_id":order_id})
        return {"status":"verified"}

    return finalize(client.transaction())
