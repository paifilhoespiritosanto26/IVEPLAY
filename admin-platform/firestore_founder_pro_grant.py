"""Founder-only PRO license grant. Not exposed as a public HTTP endpoint.

Integration must use an authenticated administrator session and an explicit
installation selection; this module never accepts an app-supplied founder flag.
"""
import re
import time

from google.cloud import firestore
from firestore_auth import ref, session_actor, AuthError


class FounderGrantError(Exception):
    pass


def grant_founder_pro_license(client, session_token, installation_id, expected_mac):
    """Atomically grant or confirm one founder PRO license, with audit trail."""
    if not isinstance(installation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", installation_id):
        raise FounderGrantError("Invalid installation ID")
    if not isinstance(expected_mac, str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", expected_mac):
        raise FounderGrantError("Invalid expected MAC")
    now = int(time.time())

    @firestore.transactional
    def apply(tx):
        actor_id, actor = session_actor(client, tx, session_token, now)
        root = ref(client, "system", "super_admin").get(transaction=tx).to_dict() or {}
        if (actor.get("role") != "super_admin" or actor.get("parent_id") is not None
                or root.get("account_id") != actor_id):
            raise AuthError("Founder authorization required")
        doc = ref(client, "installations", installation_id)
        row = doc.get(transaction=tx).to_dict() or {}
        if (row.get("app") != "pro" or row.get("mac") != expected_mac
                or row.get("blocked") or row.get("retired") or row.get("archived_at")
                or row.get("recovery_pending") or row.get("owner_id") is not None
                or row.get("trial_started_at") is not None):
            raise FounderGrantError("Installation is not eligible")
        guard = ref(client, "system", "founder_pro_permanent_grant_v1")
        prior = guard.get(transaction=tx).to_dict()
        if row.get("license_kind") == "founder_permanent":
            if (row.get("founder_authorization_source") == "admin_verified_v1"
                    and type(row.get("founder_authorized_at")) is int
                    and 0 < row["founder_authorized_at"] <= now
                    and row.get("expires_at") is None
                    and prior and prior.get("installation_id") == installation_id
                    and prior.get("actor_id") == actor_id):
                return {"status": "already_authorized", "installation_id": installation_id}
            raise FounderGrantError("Conflicting founder license")
        if row.get("license_kind") not in (None, "unknown", "trial"):
            raise FounderGrantError("Existing paid or conflicting license")
        # Unexpected expiry types must fail closed, never raise a 500 or grant access.
        expiry = row.get("expires_at")
        if expiry is not None:
            if type(expiry) is not int or expiry > now:
                raise FounderGrantError("Existing expiry requires manual review")
        # One founder PRO device grant per project. A different installation
        # requires a separately reviewed transfer, not another free grant.
        if prior:
            raise FounderGrantError("Founder grant already used; transfer review required")
        audit = ref(client, "founder_license_audit", installation_id)
        if audit.get(transaction=tx).exists:
            raise FounderGrantError("Prior grant requires review")
        tx.update(doc, {
            "license_kind": "founder_permanent",
            "expires_at": None,
            "founder_authorized_at": now,
            "founder_authorization_source": "admin_verified_v1",
        })
        tx.create(guard, {"installation_id": installation_id, "actor_id": actor_id, "created_at": now})
        tx.create(audit, {
            "installation_id": installation_id,
            "mac": expected_mac,
            "actor_id": actor_id,
            "action": "founder_pro_permanent_grant",
            "created_at": now,
        })
        return {"status": "authorized", "installation_id": installation_id}

    return apply(client.transaction())
