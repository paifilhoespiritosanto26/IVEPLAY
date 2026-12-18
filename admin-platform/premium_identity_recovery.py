"""Operator-only recovery of an absent, previously verified PREMIUM identity.

No public HTTP route, credential extraction, automatic trial, license grant,
commercial write or provider request. Requires an independently verified
historical enrollment anchor; a local fingerprint alone is NOT proof of origin.
The trusted operator must inspect the existing device and the historical evidence
in a secure environment. Never paste credentials into chat or commit them.
"""
import hashlib
import hmac
import os
import re
import time

APP = "premium"
ANCHORS = "private_premium_recovery_anchors"
AUDIT = "private_premium_recovery_audit"


class RecoveryError(RuntimeError):
    pass


def _matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _digest(value):
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def _ref(client, collection, key):
    return client.collection(collection).document(key)


def _row(client, tx, collection, key):
    return _ref(client, collection, key).get(transaction=tx).to_dict()


def _scope(env, ident, mac, fingerprint, apply):
    if (type(apply) is not bool
            or env.get("IVEPLAY_PREMIUM_RECOVERY_ENABLED") != "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or not _matches(ident, r"[a-f0-9]{32}")
            or ident != env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
            or not _matches(mac, r"02(?::[0-9A-F]{2}){5}")
            or mac != env.get("IVEPLAY_PREMIUM_RECOVERY_MAC")
            or not _matches(fingerprint, r"[a-f0-9]{64}")):
        raise RecoveryError("Recovery scope unavailable")
    if apply and (env.get("IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED") != "yes"
                  or any(env.get(k) != "no" for k in (
                      "IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED",
                      "IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED",
                      "IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED",
                      "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED"))):
        raise RecoveryError("Isolated operator approval required")


def _boundary(client, tx, *, commercial):
    project = "iveplay-fbbac" if commercial else "iveplay"
    marker = "commercial_guard" if commercial else "homologation_guard"
    other = "homologation_guard" if commercial else "commercial_guard"
    expected = dict(purpose="iveplay-commercial" if commercial else "iveplay-homologation",
                    project=project, database="(default)", synthetic_data_only=not commercial)
    if (client.project != project
            or getattr(client, "_database_string", None) != f"projects/{project}/databases/(default)"
            or _row(client, tx, "system", marker) != expected
            or _ref(client, "system", other).get(transaction=tx).exists):
        raise RecoveryError("Database boundary unavailable")


def _identity_refs(ident, mac, fingerprint):
    return (("installations", ident),
            ("device_keys", _digest(APP + ":" + fingerprint)),
            ("device_macs", _digest(APP + ":" + mac)))


def _require_absent(client, tx, paths):
    if any(_ref(client, col, key).get(transaction=tx).exists for col, key in paths):
        raise RecoveryError("Existing record requires manual reconciliation")


def _references(client, tx, collection, field, ident):
    # Two documents suffice to detect ambiguity. Never scan unrelated rows.
    query = client.collection(collection).where(field, "==", ident).limit(2)
    return list(query.stream(transaction=tx))


def _check_reverse_indexes(client, tx, ident, paths):
    for collection, expected_key in paths[1:]:
        matches = _references(client, tx, collection, "id", ident)
        if any(doc.id != expected_key or doc.to_dict() != {"id": ident} for doc in matches):
            raise RecoveryError("Conflicting identity references require review")


def _reject_other_installation(client, tx, mac):
    # The document for the intended ID must be absent too. A missing index
    # does not mean an existing installation is safe to replace.
    if _references(client, tx, "installations", "mac", mac):
        raise RecoveryError("Existing installation for MAC requires review")


def _commercial_check(client, tx, ident, mac, fingerprint):
    _boundary(client, tx, commercial=True)
    _reject_other_installation(client, tx, mac)
    _check_reverse_indexes(client, tx, ident, _identity_refs(ident, mac, fingerprint))
    _require_absent(client, tx, _identity_refs(ident, mac, fingerprint) + (
        ("commercial_mac_customers", ident), ("commercial_mac_pending", ident)))


def _private_transaction(client, tx, *, ident, mac, fingerprint, now, apply, env):
    _scope(env, ident, mac, fingerprint, apply)
    _boundary(client, tx, commercial=False)
    if type(now) is not int or now <= 0:
        raise RecoveryError("Invalid operator clock")
    root = _row(client, tx, "system", "super_admin") or {}
    owner = root.get("account_id")
    if not _matches(owner, r"[a-f0-9]{32}"):
        raise RecoveryError("Founder unavailable")
    account = _row(client, tx, "accounts", owner) or {}
    if (account.get("id") != owner or account.get("role") != "super_admin"
            or account.get("status") != "active" or account.get("parent_id") is not None
            or account.get("source") == "hosted_panel_sandbox_login"
            or (account.get("expires_at") is not None and
                (type(account["expires_at"]) is not int or account["expires_at"] <= now))):
        raise RecoveryError("Founder unavailable")

    anchor = _row(client, tx, ANCHORS, ident) or {}
    expected = {"installation_id": ident, "app": APP, "mac": mac, "owner_id": owner,
                "verified_by": owner, "source": "verified_enrollment_backup_v1",
                "status": "approved", "prior_license_kind": "unknown",
                "prior_expires_at": None, "prior_trial_started_at": None,
                "no_pending_obligations": True}
    if (any(k not in anchor or type(anchor[k]) is not type(v) or anchor[k] != v
            for k, v in expected.items())
            or not _matches(anchor.get("key_hash"), r"[a-f0-9]{64}")
            or not hmac.compare_digest(anchor["key_hash"], fingerprint)
            or not _matches(anchor.get("evidence_sha256"), r"[a-f0-9]{64}")
            or type(anchor.get("approved_at")) is not int
            or type(anchor.get("approval_expires_at")) is not int
            or not 0 < anchor["approved_at"] <= now < anchor["approval_expires_at"]
            or anchor["approval_expires_at"] - anchor["approved_at"] > 86400):
        raise RecoveryError("Independent historical identity evidence required")

    _require_absent(client, tx, (("activation_order_pending", ident),))
    _reject_other_installation(client, tx, mac)
    paths = _identity_refs(ident, mac, fingerprint)
    _require_absent(client, tx, (paths[0], (AUDIT, ident)))
    _check_reverse_indexes(client, tx, ident, paths)
    if any(_references(client, tx, collection, field, value)
           for collection in ("activation_checkout_orders", "private_asaas_mac_orders")
           for field, value in (("installation_id", ident), ("mac", mac))):
        raise RecoveryError("Prior checkout requires manual reconciliation")
    # Check both canonical paths in the same private transaction. Neither
    # index substitutes for independent enrollment evidence.
    key_index = _ref(client, *paths[1]).get(transaction=tx)
    mac_index = _ref(client, *paths[2]).get(transaction=tx)
    if mac_index.exists:
        if mac_index.to_dict() != {"id": ident}:
            raise RecoveryError("Existing MAC index requires manual reconciliation")
        paths = paths[:2]
    if key_index.exists:
        if not mac_index.exists or key_index.to_dict() != {"id": ident}:
            raise RecoveryError("Existing key index requires manual reconciliation")
        paths = paths[:1]
    device = dict(id=ident, app=APP, mac=mac, key_hash=fingerprint, owner_id=owner,
                  created_at=now, trial_started_at=None, expires_at=None,
                  blocked=False, trial_restricted=True, license_kind="unknown",
                  source="private_premium_recovery_v1")
    if not apply:
        return {"status": "ready_for_operator_review", "app": APP,
                "mac_preserved": True, "license_granted": False, "writes": 0}

    # Only new private identity documents. Do not copy or infer paid entitlement.
    for (col, key), row in zip(paths, (device, {"id": ident}, {"id": ident})):
        tx.create(_ref(client, col, key), row)
    tx.create(_ref(client, AUDIT, ident), dict(app=APP, installation_id=ident,
              actor_id=owner, recovered_at=now, evidence_sha256=anchor["evidence_sha256"],
              license_granted=False))
    tx.update(_ref(client, ANCHORS, ident), {"status": "consumed", "consumed_at": now})
    return {"status": "private_identity_restored", "app": APP,
            "mac_preserved": True, "license_granted": False, "writes": len(paths) + 2}


def recover_private_premium(private, commercial, *, ident, mac, fingerprint, apply=False):
    """Default dry-run. Apply is explicit, isolated and independently authorized.

    Database checks are not a distributed transaction. Recheck commercial
    identity using its existing admission transaction before any later linking.
    Only an authorized operator with trusted backup evidence may provision an
    anchor. This module does not create anchors or expose a web endpoint.
    """
    _scope(os.environ, ident, mac, fingerprint, apply)
    from google.cloud import firestore

    @firestore.transactional
    def inspect(tx):
        _commercial_check(commercial, tx, ident, mac, fingerprint)

    @firestore.transactional
    def restore(tx):
        return _private_transaction(private, tx, ident=ident, mac=mac,
                                    fingerprint=fingerprint, now=int(time.time()),
                                    apply=apply, env=os.environ)

    inspect(commercial.transaction())
    return restore(private.transaction())


def _inspect_history(client, tx, *, ident, mac, env):
    """Look for historical leads only. Never return hashes, tokens or approval."""
    if (env.get("IVEPLAY_PREMIUM_HISTORY_CHECK_ENABLED") != "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or not _matches(ident, r"[a-f0-9]{32}")
            or ident != env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
            or not _matches(mac, r"02(?::[0-9A-F]{2}){5}")
            or mac != env.get("IVEPLAY_PREMIUM_RECOVERY_MAC")):
        raise RecoveryError("History scope unavailable")
    _boundary(client, tx, commercial=False)
    _require_absent(client, tx, (("installations", ident),))
    if _row(client, tx, "device_macs", _digest(APP + ":" + mac)) != {"id": ident}:
        raise RecoveryError("MAC history requires review")
    _reject_other_installation(client, tx, mac)
    # A reverse index can survive a deleted installation. It is a lead only,
    # never a credential, a verified backup or permission to restore.
    keys = _references(client, tx, "device_keys", "id", ident)
    macs = _references(client, tx, "device_macs", "id", ident)
    if (len(keys) > 1 or len(macs) != 1
            or any(not _matches(doc.id, r"[a-f0-9]{64}")
                   or doc.to_dict() != {"id": ident} for doc in keys + macs)):
        raise RecoveryError("Ambiguous or invalid identity indexes")
    orders = _references(client, tx, "activation_checkout_orders", "installation_id", ident)
    by_mac = _references(client, tx, "activation_checkout_orders", "mac", mac)
    if any(doc.to_dict().get("installation_id") != ident for doc in by_mac):
        raise RecoveryError("MAC order belongs to another installation")
    if len(orders) > 1:
        raise RecoveryError("Multiple prior orders require review")
    matched = []
    for pointer, field, collection in (
            ("activation_portal_pending", "ticket_hash", "activation_portal_tickets"),
            ("activation_order_pending", "order_id", "activation_checkout_orders")):
        link = _row(client, tx, pointer, ident)
        if field == "order_id" and orders:
            if link is None:
                link = {field: orders[0].id}
            elif link.get(field) != orders[0].id:
                raise RecoveryError("Order history requires review")
        if link is None:
            continue
        if not _matches(link.get(field), r"[a-f0-9]{64}"):
            raise RecoveryError("Invalid historical pointer")
        row = _row(client, tx, collection, link[field]) or {}
        fingerprint = row.get("key_hash")
        if (row.get("installation_id") != ident
                or not _matches(fingerprint, r"[a-f0-9]{64}")
                or (field == "order_id" and (row.get("app") != APP or row.get("mac") != mac))
                or _row(client, tx, "device_keys", _digest(APP + ":" + fingerprint)) != {"id": ident}
                or (matched and not hmac.compare_digest(matched[0], fingerprint))):
            raise RecoveryError("Historical identity requires review")
        _check_reverse_indexes(client, tx, ident, _identity_refs(ident, mac, fingerprint))
        matched.append(fingerprint)
    return {"matching_references": len(matched), "writes": 0,
            "key_index_present": bool(keys),
            "recovery_authorized": False, "license_granted": False}


def inspect_premium_history(private, *, ident, mac):
    """Operator-only read-only check. Expired tickets are never redeemed."""
    from google.cloud import firestore

    @firestore.transactional
    def inspect(tx):
        return _inspect_history(private, tx, ident=ident, mac=mac, env=os.environ)

    return inspect(private.transaction(read_only=True))

def _match_presented_key(client, tx, ident, mac, fingerprint):
    """Compare the two surviving indexes. Never reconstruct a device or owner."""
    _boundary(client, tx, commercial=False)
    paths = _identity_refs(ident, mac, fingerprint)
    _require_absent(client, tx, (paths[0], (AUDIT, ident)))
    for collection, key in paths[1:]:
        if _row(client, tx, collection, key) != {"id": ident}:
            return False
    _check_reverse_indexes(client, tx, ident, paths)
    _reject_other_installation(client, tx, mac)
    return True


def observe_premium_status_failure(client, ident, presented_key, logger):
    """Short-lived private diagnostic. No HTTP result, secret log or grant."""
    env = os.environ
    if (env.get("IVEPLAY_PREMIUM_INDEX_CHECK_ENABLED") != "yes"
            or env.get("IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED") == "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or not _matches(ident, r"[a-f0-9]{32}")
            or ident != env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
            or not _matches(presented_key, r"[a-f0-9]{64}")):
        return
    mac = env.get("IVEPLAY_PREMIUM_RECOVERY_MAC")
    until = env.get("IVEPLAY_PREMIUM_INDEX_CHECK_UNTIL")
    if (not _matches(mac, r"02(?::[0-9A-F]{2}){5}")
            or not _matches(until, r"[0-9]{10}")
            or not 0 < int(until) - int(time.time()) <= 900):
        return
    fingerprint = _digest(presented_key)
    from google.cloud import firestore

    @firestore.transactional
    def inspect(tx):
        return _match_presented_key(client, tx, ident, mac, fingerprint)

    if inspect(client.transaction(read_only=True)):
        logger.warning("premium_index_check=matched_no_grant")
