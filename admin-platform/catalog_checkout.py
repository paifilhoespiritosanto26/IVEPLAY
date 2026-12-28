"""Authenticated app-to-Mercado Pago handoff for direct catalog installations.

Only the device's request for a one-use ticket may create a binding. No trial,
license, customer record, hint or payment is transferred between databases.
"""
import hmac
import logging
import os
import re

from google.cloud import firestore

import firestore_auth as auth
import firestore_devices as devices
import founder_sale_inbox
from mac_license_transition_preflight import MacTransitionError

SOURCE = "catalog_mp_v1"
logger = logging.getLogger(__name__)


def require(condition, stage):
    if not condition:
        # Stage names are constants. Never log device or account data.
        logger.warning("catalog_mac rejected=%s", stage)
        raise MacTransitionError("Checkout proof unavailable")


def indexes(db, row):
    for collection, field in (("device_keys", "key_hash"), ("device_macs", "mac")):
        yield auth.ref(db, collection, devices.digest(row["app"] + ":" + row[field]))


def founder(client, tx, now):
    require(client is not None and client.project == "iveplay"
            and client._database_string == "projects/iveplay/databases/(default)", "source")
    import panel_registry as registry
    if registry.customer_service():
        registry.check(client, tx)
    else:
        marker = auth.ref(client, "system", "homologation_guard").get(transaction=tx).to_dict()
        require(marker == {"purpose": "iveplay-homologation", "project": "iveplay",
                           "database": "(default)", "synthetic_data_only": True}
                and not auth.ref(client, "system", "commercial_guard").get(transaction=tx).exists, "boundary")
    lock = auth.ref(client, "system", "super_admin").get(transaction=tx).to_dict() or {}
    root = lock.get("account_id")
    require(root and lock == {"account_id": root}, "owner")
    actor = auth.account_chain(client, tx, root, now)[root]
    seller = founder_sale_inbox.binding(root, actor)
    require(seller, "founder")
    return root, seller


def identity(client, ident, binding, now, *, first_ticket=False, require_unassigned=False):
    """Read an authenticated registration. A device hint alone proves nothing."""
    require(client is not None, "source")

    @firestore.transactional
    def read(tx):
        def get(name, key):
            return auth.ref(client, name, key).get(transaction=tx).to_dict() or {}

        row = get("installations", ident)
        if not isinstance(row.get("key_hash"), str) or not hmac.compare_digest(row["key_hash"], binding):
            raise devices.DeviceError("Invalid device credentials")
        require(row.get("id") == ident and row.get("app") in devices.APPS
                and re.fullmatch(r"02(?::[0-9A-F]{2}){5}", row.get("mac") or "")
                and row.get("blocked") is False and row.get("license_kind") in (None, "unknown", "trial")
                and not any(row.get(k) for k in ("retired", "archived_at", "recovery_pending", "referral_code")),
                "installation")
        hint = row.get("registration_hint_index_id")
        require(row.get("trial_restricted") is True and type(row.get("repeat_registration")) is bool
                and re.fullmatch("[0-9a-f]{64}", hint or "")
                and get("registration_hint_index", hint).get("app") == row["app"], "registration")
        check_indexes(client, tx, row)
        root, seller = founder(client, tx, now)
        require(row.get("owner_id") in (None, root), "owner")
        require(not require_unassigned or row.get("owner_id") is None, "owner")
        expected = dict(id=ident, app=row["app"], mac=row["mac"], owner_id=seller, key_hash=binding)
        if first_ticket and row.get("owner_id") is None:
            from reseller_codes import enabled
            if enabled():
                expected["seller_choice"] = "open"
        return expected
    return read(client.transaction())


def check_indexes(client, tx, row):
    docs = list(tx.get_all(list(indexes(client, row))))
    require(len(docs) == 2 and all(doc.to_dict() == {"id": row["id"]} for doc in docs), "index")


def check_target(repo, tx, expected):
    seller = expected["owner_id"]
    repo._check_billing_owner(tx, seller)
    account = auth.ref(repo.client, "accounts", seller).get(transaction=tx).to_dict() or {}
    require(account.get("id") == seller and account.get("source") == "commercial_bootstrap_v1"
            and account.get("role") == "super_admin"
            and account.get("status") == "active" and account.get("parent_id") is None, "merchant")


def check_mount(repo):
    """Once per worker. Check both guards and founder wallets without reading any devices."""
    from mp_activation import enabled
    try:
        require(enabled(os.environ), "checkout")
        now = int(repo.clock())
        client = repo.catalog_client
        _, seller = firestore.transactional(lambda tx: founder(client, tx, now))(client.transaction())

        def read(tx):
            owner = {"owner_id": seller}
            check_target(repo, tx, owner)
            repo._seller(tx, owner, now)
        repo._run(read)
        logger.warning("catalog_mac founder_ready=true scoped=%s", bool(os.getenv("IVEPLAY_MP_PILOT_MAC")))
        return True
    except Exception as exc:
        logger.warning("catalog_mac founder_ready=false type=%s", type(exc).__name__)
        return False


def verify_link(repo, tx, ident, row, now):
    """Recheck both sides on subsequent ticket, browser and device reads."""
    if row.get("source") != SOURCE:
        return
    choice = row.get("seller_choice")
    expected = identity(repo.catalog_client, ident, row["key_hash"], now,
                        require_unassigned=choice in ("open", "pending", "confirmed"))
    check_target(repo, tx, expected)
    if choice == "confirmed":
        from reseller_codes import confirmed_owner
        expected["owner_id"] = confirmed_owner(repo, tx, expected)
    require(all(row.get(k) == v for k, v in expected.items()), "pair")
    check_indexes(repo.client, tx, expected)


def prepare(repo, tx, ident, device_key, now):
    """Prepare create-only writes for the ticket transaction, never replace a binding."""
    from mp_activation import enabled
    devices.validate_key(device_key)
    require(enabled(os.environ) and re.fullmatch("[0-9a-f]{32}", ident), "checkout")
    ref = auth.ref(repo.client, "installations", ident)
    require(not ref.get(transaction=tx).exists, "conflict")
    expected = identity(repo.catalog_client, ident, devices.digest(device_key), now, first_ticket=True)
    pilot = os.getenv("IVEPLAY_MP_PILOT_MAC")
    require(not pilot or pilot.upper() == expected["mac"], "scope")
    check_target(repo, tx, expected)
    row = dict(expected, source=SOURCE, created_at=now, trial_started_at=None,
               expires_at=None, trial_restricted=True, license_kind="unknown", blocked=False)
    refs = list(indexes(repo.client, row))
    writes = [(ref, row)] + [(index, {"id": ident}) for index in refs]
    refs.extend(auth.ref(repo.client, name, ident) for name in (
        "app_reseller_assignments", "mp_mac_pending", "commercial_mac_pending", "commercial_mac_customers",
        "commercial_mac_ticket_pending", "commercial_mac_session_pending"))
    docs = list(tx.get_all(refs))
    require(len(docs) == len(refs) and not any(doc.exists for doc in docs), "collision")
    return row, writes


def legacy_commercial_status(panel, ident, key):
    """Read only, with the same device proof and guards as the native endpoint."""
    from commercial_checkout_http import enabled
    from panel_registry import customer_service
    checkout = panel.extensions.get("iveplay_commercial_checkout")
    if (not customer_service() or not checkout or not enabled()
            or os.getenv("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED") != "yes"):
        raise devices.DeviceError("Device unavailable")
    reader = checkout.extensions.get("iveplay_catalog_status")
    if not reader:
        raise devices.DeviceError("Device unavailable")
    try:
        result = reader(ident, key)
    except (devices.DeviceError, MacTransitionError) as exc:
        raise devices.DeviceError("Device unavailable") from exc
    if (not isinstance(result, dict) or result.get("app") not in devices.APPS
            or result.get("blocked") is not False or result.get("homologation_only")
            or result.get("license_kind") not in ("paid", "founder_permanent")):
        raise devices.DeviceError("Device unavailable")
    return result


def effective_status(panel, ident, key, local):
    """Prefer verified paid access. Only a confirmed absence permits a missing first trial."""
    from commercial_checkout_http import enabled
    from flask import request
    checkout = panel.extensions.get("iveplay_commercial_checkout")
    if (not checkout or not enabled() or os.getenv("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED") != "yes"
            or local["blocked"] or local["recovery_pending"]
            or local["license_kind"] not in ("unknown", "trial") or local.get("homologation_only")):
        return local
    reader = checkout.extensions.get("iveplay_catalog_status")
    if reader:
        try:
            paid = reader(ident, key, for_catalog=True)
            if paid is None:
                if (request.method == "GET" and not local["active"] and not local["trial_used"]
                        and local["license_kind"] == "unknown" and local["expires_at"] is None):
                    from catalog_trials import start_missing
                    return start_missing(panel.extensions["iveplay_catalog_client"], ident, key, local)
                return local
            if (paid["active"] and paid["license_kind"] == "paid"
                    and (paid["app"], paid["mac"]) == (local["app"], local["mac"])):
                return paid
        except (devices.DeviceError, MacTransitionError):
            pass
        except Exception as exc:
            logger.warning("catalog_mac status_unavailable=%s", type(exc).__name__)
    return local
