"""Single-installation PREMIUM recovery. HTTP callers may only preview."""
import os
import time
import premium_index_check as p
import premium_history_audit as history


def _scope(ident, key, apply):
    env = os.environ
    mac = env.get("IVEPLAY_PREMIUM_RECOVERY_MAC")
    until = env.get("IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL")
    mode = "quarantine" if apply else "preview"
    if (type(apply) is not bool or env.get("FIRESTORE_EMULATOR_HOST")
            or env.get("IVEPLAY_PREMIUM_TRIAL_RECOVERY_MODE") != mode
            or env.get("IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED") == "yes"
            or not p._matches(until, r"[0-9]{10}")
            or not 0 < int(until) - int(time.time()) <= 900
            or not p._matches(ident, r"[0-9a-f]{32}")
            or ident != env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
            or not p._matches(key, r"[0-9a-f]{64}")
            or not p._matches(mac, r"02(?::[0-9A-F]{2}){5}")):
        raise p.RecoveryError("Recovery unavailable")
    return mac


def _candidate(db, tx, ident, mac, fingerprint):
    # Verify the actual key index before consulting any historical evidence.
    paths = p._identity_refs(ident, mac, fingerprint)
    if p._row(db, tx, *paths[1]) != {"id": ident}:
        raise p.RecoveryError("Identity unavailable")
    report = history._inspect(db, tx, ident, mac)
    if (report["pilot_trial"] != "prior_three_day_trial"
            or not report["unchanged"] or not report["same_creation_time"]
            or report["seller_history"] != "no_attribution_event_found"
            or any(report[k] for k in (
                "client_contacts", "device_claim_codes", "activation_portal_pending",
                "activation_order_pending", "private_premium_recovery_anchors",
                "activation_portal_tickets", "activation_checkout_orders",
                "private_asaas_mac_orders", "persistent_trial_index", "audit_events",
                "temporary_recovery_reference", "checkout_session", "private_receipt"))
            or p._references(db, tx, "audit_events", "actor_id", ident)
            or p._references(db, tx, "verified_list_bindings", "id", ident)):
        raise p.RecoveryError("Historical review required")
    pilot = p._ref(db, "system", "clean_install_premium_trial_v1").get(transaction=tx)
    data = pilot.to_dict()
    start, end = data["started_at"], data["expires_at"]
    hints = p._references(db, tx, "registration_hint_index", "trial_started_at", start)
    if (set(data) != {"started_at", "expires_at", "installation_id"}
            or end > int(time.time()) or len(hints) != 1
            or not p._matches(hints[0].id, r"[a-f0-9]{64}")
            or hints[0].to_dict() != dict(app="premium", trial_started_at=start,
                                         trial_expires_at=end)
            or any(d.create_time is None or d.create_time != d.update_time
                   or d.create_time.isoformat() != report["created_at"]
                   for d in (pilot, hints[0]))):
        raise p.RecoveryError("Inconsistent trial history")
    # Possession of the original device credential cannot establish a seller
    # or undo an unknown prior block. Keep the installation quarantined.
    return dict(id=ident, mac=mac, app="premium", key_hash=fingerprint,
                owner_id=None, referral_code=None, blocked=True, recovery_pending=True,
                trial_restricted=True, trial_started_at=start, expires_at=end,
                created_at=start, license_kind="trial", registration_hint_index_id=hints[0].id,
                source="premium_expired_trial_recovery_v1")


def preview(db, ident, key):
    mac = _scope(ident, key, False)
    if os.environ.get("IVEPLAY_PREMIUM_FOUNDER_PREFLIGHT_ENABLED") == "yes":
        from mac_commercial_client import create_commercial_client
        from premium_founder_preflight import preview_founder
        commercial = create_commercial_client()
        try:
            return preview_founder(db, commercial, ident, key)["status"]
        finally:
            commercial.close()
    from google.cloud import firestore

    @firestore.transactional
    def read(tx):
        _candidate(db, tx, ident, mac, p._digest(key))
        return "matched_expired_trial_no_grant"

    return read(db.transaction(read_only=True))


def quarantine(private, commercial, ident, key):
    """Operator-only. Never called by status. No distributed transaction.
    Commercial admission must independently recheck both databases later.
    """
    mac = _scope(ident, key, True)
    fingerprint = p._digest(key)
    from google.cloud import firestore

    @firestore.transactional
    def check(tx):
        p._boundary(commercial, tx, commercial=True)
        paths = p._identity_refs(ident, mac, fingerprint)
        p._require_absent(commercial, tx, paths + (
            ("commercial_mac_customers", ident), ("commercial_mac_pending", ident)))
        p._reject_other_installation(commercial, tx, mac)
        p._check_reverse_indexes(commercial, tx, ident, paths)

    @firestore.transactional
    def restore(tx):
        row = _candidate(private, tx, ident, mac, fingerprint)
        if _scope(ident, key, True) != mac:
            raise p.RecoveryError("Scope changed")
        tx.create(p._ref(private, "installations", ident), row)
        tx.create(p._ref(private, p.AUDIT, ident), dict(
            app="premium", installation_id=ident, recovered_at=int(time.time()),
            source=row["source"], license_granted=False, ownership_verified=False))
        return "quarantined_no_grant"

    check(commercial.transaction(read_only=True))
    return restore(private.transaction())


def pending_status(db, ident, key):
    """Revalidate the original installation. Never persist or grant access."""
    from google.cloud import firestore
    from firestore_devices import state
    mac = _scope(ident, key, False)

    @firestore.transactional
    def read(tx):
        row = _candidate(db, tx, ident, mac, p._digest(key))
        result = state(row, int(time.time()))
        if (_scope(ident, key, False) != mac
                or os.environ.get("IVEPLAY_PREMIUM_PENDING_STATUS_ENABLED") != "yes"
                or os.environ.get("IVEPLAY_PREMIUM_FOUNDER_PREFLIGHT_ENABLED") != "yes"
                or result["active"] or result["trial_available"]
                or not result["blocked"] or not result["recovery_pending"]):
            raise p.RecoveryError("Pending status unavailable")
        return result

    return read(db.transaction(read_only=True))