"""Operator-only PREMIUM history checks. No credentials or records in output."""
import os
import premium_index_check as p


def pilot_state(row, ident, created):
    """A historical trial is a reconciliation signal, never an ownership grant."""
    if not row or row.get("installation_id") != ident:
        return "no_match"
    start, end = row.get("started_at"), row.get("expires_at")
    if (type(start) is not int or type(end) is not int or start <= 0
            or end - start != 3 * 86400 or created is None
            or not start <= created.timestamp() < end):
        return "review_required"
    return "prior_three_day_trial"


def _inspect(client, tx, ident, mac):
    p._boundary(client, tx, commercial=False)
    index = p._digest("premium:" + mac)
    if p._row(client, tx, "device_macs", index) != {"id": ident}:
        raise p.RecoveryError("MAC mismatch")
    p._require_absent(client, tx, (("installations", ident), (p.AUDIT, ident)))
    p._reject_other_installation(client, tx, mac)
    docs = []
    for collection in ("device_macs", "device_keys"):
        rows = p._references(client, tx, collection, "id", ident)
        if (len(rows) != 1 or rows[0].to_dict() != {"id": ident}
                or not p._matches(rows[0].id, r"[a-f0-9]{64}")):
            raise p.RecoveryError("Missing or ambiguous index")
        docs.append(rows[0])
    if docs[0].id != index:
        raise p.RecoveryError("Reverse MAC mismatch")
    created = docs[0].create_time
    same = created is not None and created == docs[1].create_time
    result = {
        "same_creation_time": same,
        "created_at": created.isoformat() if same else None,
        "unchanged": all(d.create_time and d.create_time == d.update_time for d in docs),
        "recovery_authorized": False,
        "license_granted": False,
        "trial_granted": False,
    }
    pilot = p._row(client, tx, "system", "clean_install_premium_trial_v1")
    result["pilot_trial"] = pilot_state(pilot, ident, created if same else None)
    for name in ("client_contacts", "device_claim_codes", "activation_portal_pending",
                 "activation_order_pending", "private_premium_recovery_anchors"):
        result[name] = p._ref(client, name, ident).get(
            transaction=tx, field_paths=["app"]).exists
    for name in ("activation_portal_tickets", "activation_checkout_orders",
                 "private_asaas_mac_orders", "persistent_trial_index", "audit_events"):
        fields = [("installation_id", ident)]
        if name == "persistent_trial_index":
            fields.append(("id", ident))
        else:
            fields.append(("mac", mac))
        if name == "audit_events":
            fields.extend([("target_id", ident), ("source_id", ident)])
        result[name] = any(p._references(client, tx, name, f, v) for f, v in fields)
    return result


def inspect_history(client):
    env = os.environ
    ident = env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
    mac = env.get("IVEPLAY_PREMIUM_RECOVERY_MAC")
    if (env.get("IVEPLAY_PREMIUM_HISTORY_CHECK_ENABLED") != "yes"
            or env.get("IVEPLAY_PREMIUM_RECOVERY_APPLY_ENABLED") == "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or not p._matches(ident, r"[a-f0-9]{32}")
            or not p._matches(mac, r"02(?::[0-9A-F]{2}){5}")):
        raise p.RecoveryError("Invalid history scope")
    from google.cloud import firestore

    @firestore.transactional
    def read(tx):
        return _inspect(client, tx, ident, mac)

    return read(client.transaction(read_only=True))


if __name__ == "__main__":
    import json
    try:
        from commercial_pilot_identity import _open_source
        db = _open_source()
        try:
            print(json.dumps(inspect_history(db), sort_keys=True))
        finally:
            db.close()
    except Exception as exc:
        raise SystemExit("Diagnostic stopped: " + type(exc).__name__) from None
