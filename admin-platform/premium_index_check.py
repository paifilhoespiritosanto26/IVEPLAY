"""Private read-only PREMIUM index diagnostic. No recovery, writes or grants."""
import hashlib
import os
import re
import time

APP = "premium"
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
