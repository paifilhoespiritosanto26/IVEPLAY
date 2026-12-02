"""Offline checks only. No webhook endpoint, signature verification or ledger writes.
A future adapter must authenticate observations with the provider independently.
Never accept an observation directly from a browser or an unverified webhook.
"""
from dataclasses import dataclass
from wallet_payment_provider import PayoutIntent

@dataclass(frozen=True)
class PayoutObservation:
    provider_reference: str
    request_id: str
    seller_account_ref: str
    destination_ref: str
    amount_cents: int
    currency: str
    status: str

def reconcile(intent: PayoutIntent, expected_reference: str, observation: PayoutObservation,
              previous_status: str = "pending") -> str:
    if not isinstance(expected_reference, str) or not expected_reference.strip():
        raise ValueError("Missing stored provider reference")
    if (observation.provider_reference != expected_reference
        or observation.request_id != intent.request_id
        or observation.seller_account_ref != intent.seller_account_ref
        or observation.destination_ref != intent.verified_destination_ref
        or type(observation.amount_cents) is not int
        or observation.amount_cents != intent.net_cents
        or observation.currency != intent.currency):
        raise ValueError("Payout reconciliation mismatch")
    allowed = ("pending", "settled", "failed")
    if previous_status not in allowed or observation.status not in allowed:
        raise ValueError("Unknown payout status")
    if previous_status == observation.status:
        return "no_change"
    if previous_status != "pending":
        raise ValueError("Conflicting terminal payout status; manual review required")
    return "review_success" if observation.status == "settled" else "review_failure"
