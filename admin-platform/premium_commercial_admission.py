"""Isolated operator function. Never expose through GET, preview or device routes.
The operator must review possible historical blocks and authorize a new seller.
The original credential stays in process. No private writes or entitlements.
"""
import os
import time
import premium_index_check as p
from premium_trial_recovery import _candidate
from premium_founder_preflight import _check_destination


def _scope(ident):
    from commercial_device_enrollment import operator_guard
    operator_guard()
    env = os.environ
    mac = env.get("IVEPLAY_PREMIUM_RECOVERY_MAC")
    seller = env.get("IVEPLAY_PREMIUM_NEW_FOUNDER_ID")
    until = env.get("IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL")
    if (env.get("FIRESTORE_EMULATOR_HOST")
            or env.get("IVEPLAY_PREMIUM_TRIAL_RECOVERY_MODE") != "commercial_admission"
            or env.get("IVEPLAY_PREMIUM_PILOT_ADMISSION_ENABLED") != "yes"
            or env.get("IVEPLAY_COMMERCIAL_PILOT_ADMISSION_ENABLED") != "yes"
            or env.get("IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED") == "yes"
            or env.get("IVEPLAY_PREMIUM_PENDING_STATUS_ENABLED") == "yes"
            or not p._matches(until, r"[0-9]{10}")
            or not 0 < int(until) - int(time.time()) <= 900
            or not p._matches(ident, r"[a-f0-9]{32}")
            or env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID") != ident
            or not p._matches(mac, r"02(?::[A-F0-9]{2}){5}")
            or not p._matches(seller, r"[a-f0-9]{32}")):
        raise p.RecoveryError("Premium admission unavailable")
    return mac, seller, until


def admit(private, commercial, ident, key, *, customer_id, expected_tax_id,
          historical_review_approved=False):
    if not p._matches(key, r"[a-f0-9]{64}"):
        raise p.RecoveryError("Invalid credential")
    return _admit_verified_index(private, commercial, ident, p._digest(key),
        customer_id=customer_id, expected_tax_id=expected_tax_id,
        historical_review_approved=historical_review_approved)


def _admit_verified_index(private, commercial, ident, fingerprint, *, customer_id,
                          expected_tax_id, historical_review_approved=False):
    # Local operator only. _candidate validates the presented fingerprint
    # against the original key index twice before any enrollment.
    from google.cloud import firestore
    from commercial_customer_verification import verify_customer
    from commercial_device_enrollment import _plan_identity, create_records
    from mac_commercial_preflight import verify_commercial_configuration
    if historical_review_approved is not True:
        raise p.RecoveryError("Operator review required")
    if not p._matches(fingerprint, r"[a-f0-9]{64}"):
        raise p.RecoveryError("Invalid proof")
    scope = _scope(ident)
    mac, seller, _ = scope
    project, database = verify_commercial_configuration(os.environ, commercial)
    if (project, database) != ("iveplay-fbbac", "(default)"):
        raise p.RecoveryError("Unexpected destination")

    @firestore.transactional
    def source(tx):
        return _candidate(private, tx, ident, mac, fingerprint)

    def destination(tx):
        _check_destination(commercial, tx, ident, mac, fingerprint, seller)
        p._require_absent(commercial, tx, (
            ("commercial_mac_ticket_pending", ident),
            ("commercial_mac_session_pending", ident),
            ("premium_admission_audit", ident)))
        for collection in ("commercial_mac_orders", "activation_sales", "commercial_mac_receipts"):
            if p._references(commercial, tx, collection, "installation_id", ident):
                raise p.RecoveryError("Existing commercial history")

    before = source(private.transaction(read_only=True))
    firestore.transactional(destination)(commercial.transaction(read_only=True))
    customer = verify_customer(customer_id, expected_tax_id)
    if customer != customer_id or source(private.transaction(read_only=True)) != before:
        raise p.RecoveryError("Review changed")

    @firestore.transactional
    def apply(tx):
        destination(tx)
        if _scope(ident) != scope:
            raise p.RecoveryError("Scope changed")
        now = int(time.time())
        records = _plan_identity("premium", fingerprint, seller, customer, ident, mac, now)
        create_records(commercial, tx, records, project, database, now)
        tx.create(p._ref(commercial, "premium_admission_audit", ident),
                  dict(app="premium", seller_id=seller, created_at=now,
                       historical_owner_verified=False, license_granted=False))
        return dict(status="admitted", app="premium", active=False, payment_created=False)

    return apply(commercial.transaction())
