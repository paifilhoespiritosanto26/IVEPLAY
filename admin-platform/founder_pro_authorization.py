"""One-time operator approval. No public endpoint and no client-supplied grant."""
import hashlib
import hmac
import os
import re
import time


def approve(tx, client, mac, fingerprint, now):
    if (not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", mac)
            or not re.fullmatch(r"[0-9a-f]{64}", fingerprint)):
        raise ValueError("Invalid installation selection")
    def digest(value):
        return hashlib.sha256(value.encode("ascii")).hexdigest()
    def read(collection, key):
        return client.collection(collection).document(key).get(transaction=tx).to_dict() or {}
    marker = client.collection("system").document("pro_founder_authorization_v1")
    if marker.get(transaction=tx).exists:
        return False
    ident = read("device_macs", digest("pro:" + mac)).get("id")
    key_index = read("device_keys", digest("pro:" + fingerprint))
    if (not isinstance(ident,str) or not re.fullmatch("[a-f0-9]{32}",ident)
            or key_index.get("id") != ident or key_index.get("revoked")):
        raise ValueError("Installation indexes disagree")
    doc = client.collection("installations").document(ident)
    row = doc.get(transaction=tx).to_dict() or {}
    if (row.get("id") != ident or row.get("app") != "pro" or row.get("mac") != mac
            or not hmac.compare_digest(row.get("key_hash",""),fingerprint)
            or row.get("blocked") is not False or row.get("retired") or row.get("archived_at")
            or row.get("recovery_pending") or row.get("owner_id") is not None
            or row.get("license_kind") not in (None,"trial")
            or (row.get("expires_at") is not None and row.get("license_kind") != "trial")):
        raise ValueError("Installation not eligible")
    tx.create(marker,dict(installation_id=ident,approved_at=now,source="admin_verified_v1"))
    tx.update(doc,dict(license_kind="founder_permanent",expires_at=None,
                       founder_authorized_at=now,founder_authorization_source="admin_verified_v1",
                       trial_restricted=True))
    return True


def apply_configured_approval(client):
    if os.environ.get("IVEPLAY_PRO_FOUNDER_APPROVAL") != "verified_once":
        return False
    from firestore_private_preflight import verify_private_database
    from google.cloud import firestore
    verify_private_database(client)
    return firestore.transactional(approve)(
        client.transaction(), client, os.environ.get("IVEPLAY_PRO_FOUNDER_MAC",""),
        os.environ.get("IVEPLAY_PRO_FOUNDER_FINGERPRINT",""), int(time.time()))
