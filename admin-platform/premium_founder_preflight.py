"""Read-only evaluation of a prospective PREMIUM sale. No admission or payment."""
import os
import time
import premium_trial_recovery as recovery
import premium_index_check as p


def _check_destination(client, tx, ident, mac, fingerprint, seller):
    from firestore_auth import account_chain
    p._boundary(client, tx, commercial=True)
    paths = p._identity_refs(ident, mac, fingerprint)
    p._require_absent(client, tx, paths + (
        ("commercial_mac_customers", ident), ("commercial_mac_pending", ident)))
    p._reject_other_installation(client, tx, mac)
    p._check_reverse_indexes(client, tx, ident, paths)
    if p._row(client, tx, "system", "super_admin") != {"account_id": seller}:
        raise p.RecoveryError("Founder changed")
    chain = account_chain(client, tx, seller, int(time.time()))
    root = chain.get(seller, {})
    if (len(chain) != 1 or root.get("id") != seller
            or root.get("role") != "super_admin" or root.get("status") != "active"
            or root.get("parent_id") is not None
            or root.get("source") != "commercial_bootstrap_v1"):
        raise p.RecoveryError("Commercial founder unavailable")
    wallet = p._row(client, tx, "commercial_wallets", seller) or {}
    credits = p._row(client, tx, "credit_wallets", seller) or {}
    balances = [wallet.get(k) for k in ("available_cents", "reserved_cents", "revision")]
    if (wallet.get("seller_id") != seller or wallet.get("environment") != "production"
            or wallet.get("currency") != "BRL" or credits.get("account_id") != seller
            or any(type(x) is not int or x < 0 for x in balances + [credits.get("balance")])):
        raise p.RecoveryError("Commercial wallets unavailable")


def preview_founder(private, commercial, ident, key):
    """Use only the original status credential and operator-pinned commercial root.
    Independent snapshots cannot authorize later writes. Recheck before admission.
    """
    mac = recovery._scope(ident, key, False)
    seller = os.environ.get("IVEPLAY_PREMIUM_NEW_FOUNDER_ID")
    if not p._matches(seller, r"[0-9a-f]{32}"):
        raise p.RecoveryError("Explicit commercial founder required")
    from google.cloud import firestore
    fingerprint = p._digest(key)

    @firestore.transactional
    def source(tx):
        return recovery._candidate(private, tx, ident, mac, fingerprint)

    @firestore.transactional
    def target(tx):
        _check_destination(commercial, tx, ident, mac, fingerprint, seller)

    first = source(private.transaction(read_only=True))
    target(commercial.transaction(read_only=True))
    if (source(private.transaction(read_only=True)) != first
            or recovery._scope(ident, key, False) != mac
            or os.environ.get("IVEPLAY_PREMIUM_NEW_FOUNDER_ID") != seller):
        raise p.RecoveryError("Review changed during preview")
    return dict(status="prospective_founder_checked", historical_owner_verified=False,
                customer_verified=False, enrollment_created=False, license_granted=False,
                payment_created=False, writes=0)
