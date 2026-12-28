"""One-use customer invitation for the first commercial app license only.

The private registry supplies identity, never payment data. All code transitions,
session changes and the final assignment are serialized in the commercial DB.
"""
import hashlib
import os
import re
import secrets

from flask import jsonify, request
from google.cloud import firestore

import commercial_resellers as resellers
import firestore_auth as auth
import mp_credits
import mp_merchants
import mp_orders
from founder_sale_inbox import pinned
from firestore_contention import retry_conflict
from mac_license_transition_preflight import MacTransitionError

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
TTL = 900
CODES = "app_reseller_codes"
LINKS = "app_reseller_assignments"


class ChoiceError(Exception):
    def __init__(self, reason="invalid_code"):
        self.reason = reason
        super().__init__(reason)


def check(condition, reason="invalid_code"):
    if not condition:
        raise ChoiceError(reason)


def enabled():
    from mp_activation import enabled as mp_enabled
    return (os.getenv("IVEPLAY_MP_RESELLER_CHECKOUT") == "yes"
            and os.getenv("IVEPLAY_FOUNDER_SALE_INBOX") == "yes" and mp_enabled(os.environ))


def get(tx, doc):
    return doc.get(transaction=tx).to_dict() or {}


def digest(code):
    return hashlib.sha256(("iveplay-app-v1:" + code).encode("ascii")).hexdigest()


def confirmed_owner(repo, tx, expected):
    """A paid entitlement survives a subsequent change to the seller's wallet."""
    record = get(tx, auth.ref(repo.client, LINKS, expected["id"]))
    seller = record.get("seller_id")
    if not (record.get("founder") == expected["owner_id"]
            and record.get("app") == expected["app"]
            and record.get("installation_id") == expected["id"]
            and record.get("device_proof") == fingerprint(expected)
            and re.fullmatch("[0-9a-f]{32}", seller or "")
            and seller != expected["owner_id"] and record.get("confirmed") is True):
        raise MacTransitionError("Unverified assignment")
    return seller


def fingerprint(row):
    material = "|".join(row[k] for k in ("id", "app", "mac", "key_hash"))
    return hashlib.sha256(material.encode("ascii")).hexdigest()


def seller_profile(private, now, *, session=None, panel_id=None):
    @firestore.transactional
    def read(tx):
        root, _ = resellers.roots()
        if session is not None:
            uid, actor = auth.session_actor(private, tx, session, now)
        else:
            uid = panel_id
            actor = auth.account_chain(private, tx, uid, now)[uid]
        owner = resellers.identity(uid, actor)
        check(owner and pinned(private, root, tx) and actor.get("email_verified") is not False,
              "seller_unavailable")
        profile = get(tx, auth.ref(private, "seller_profiles", uid))
        label = profile.get("display_name") if profile.get("enabled") is True else None
        if not isinstance(label, str) or not label.strip():
            label = "Revendedor IVEPLAY"
        # A public display name only. Never copy the panel login, e-mail or phone.
        return uid, owner, " ".join(label.split())[:80]
    return read(private.transaction(read_only=True, max_attempts=2))


def seller_ready(repo, tx, owner, now):
    try:
        repo._seller(tx, {"owner_id":owner}, now)
        merchant = mp_merchants.merchant(owner, os.environ, repo.client, tx)
        mp_merchants.check_owner(repo, tx, owner, merchant)
        _, balance, held, cost = mp_credits.wallet(repo, tx, owner, now)
        check(balance - held >= cost, "seller_unavailable")
        return merchant
    except (auth.AuthError, MacTransitionError, ValueError, KeyError, TypeError) as exc:
        raise ChoiceError("seller_unavailable") from exc


def fresh(repo, tx, row):
    from catalog_checkout import SOURCE
    ident = row["id"]
    check(row.get("source") == SOURCE and row.get("seller_choice") in ("open", "pending")
          and row.get("owner_id") == resellers.roots()[1]
          and row.get("license_kind") == "unknown" and row.get("expires_at") is None
          and row.get("trial_started_at") is None and row.get("blocked") is False
          and not any(row.get(k) for k in ("archived_at","retired","recovery_pending","last_plan_months")),
          "choice_closed")
    for name in (LINKS, "mp_mac_pending", "commercial_mac_pending", "commercial_mac_customers"):
        check(not auth.ref(repo.client, name, ident).get(transaction=tx).exists, "choice_closed")


def code_document(repo, row):
    key = row.get("choice_digest")
    check(isinstance(key, str) and re.fullmatch("[a-f0-9]{64}", key))
    return auth.ref(repo.client, CODES, key)


def current(code, row, now):
    return (code.get("installation_id") == row["id"]
            and code.get("device_proof") == fingerprint(row)
            and type(code.get("expires_at")) is int and code["expires_at"] > now)


def portal_view(repo, tx, row, now):
    choice = row.get("seller_choice")
    if choice == "confirmed":
        return dict(choice="confirmed", seller_name=row["seller_label"])
    if choice == "open":
        return dict(choice="open") if enabled() else {}
    if choice == "pending":
        code = get(tx, code_document(repo, row))
        if not current(code, row, now):
            return dict(choice="expired")
        info = dict(choice="waiting", code_expires_at=code["expires_at"])
        if code.get("seller_id"):
            info.update(choice="claimed", seller_name=code["label"], match=code["match"],
                        challenge=code["challenge"])
        return info
    return {}


def customer_choice(repo, ident, token, action, challenge):
    from commercial_browser_handoff import token_hash
    check(action in ("generate", "confirm", "direct") and isinstance(challenge, str)
          and (re.fullmatch("[0-9a-f]{32}", challenge) if action=="confirm" else not challenge))
    check(enabled() or action == "direct", "sales_closed")
    key = token_hash(token)
    device = auth.ref(repo.client, "installations", ident)
    session = auth.ref(repo.client, "commercial_mac_sessions", key)
    link = auth.ref(repo.client, LINKS, ident)

    def apply(tx):
        now = int(repo.clock())
        row = repo._device(tx, ident, token)
        fresh(repo, tx, row)
        old = code_document(repo, row) if row["seller_choice"] == "pending" else None
        if action == "generate":
            expires = min(now + TTL, get(tx, session)["expires_at"])
            check(expires - now >= 60, "session_short")
            check(now - row.get("choice_generated", 0) >= 10, "slow_down")
            code = "".join(secrets.choice(ALPHABET) for _ in range(10))
            hashed = digest(code)
            if old is not None:
                tx.delete(old)
            tx.create(auth.ref(repo.client, CODES, hashed), dict(installation_id=ident,
                device_proof=fingerprint(row), expires_at=expires, created_at=now))
            tx.update(device, dict(seller_choice="pending",choice_digest=hashed,choice_generated=now))
            return dict(choice="waiting", code="IVE-"+code[:5]+"-"+code[5:],code_expires_at=expires)
        if action == "direct":
            if old is not None:
                tx.delete(old)
            tx.update(device, dict(seller_choice="direct",choice_digest=firestore.DELETE_FIELD))
            return dict(choice="direct")
        check(old is not None)
        rec = get(tx, old)
        check(current(rec, row, now) and rec.get("challenge") == challenge and rec.get("seller_id"))
        try:
            uid, seller, name = seller_profile(repo.catalog_client, now, panel_id=rec["panel_id"])
        except auth.AuthError as exc:
            raise ChoiceError("seller_unavailable") from exc
        check(seller == rec["seller_id"] and name == rec["label"], "seller_unavailable")
        merchant = seller_ready(repo, tx, seller, now)
        check(merchant == rec["merchant"], "seller_unavailable")
        now = int(repo.clock())
        check(current(rec, row, now))
        # A create-only audit record is also the durable proof for future reads.
        tx.create(link, dict(installation_id=ident, founder=row["owner_id"], app=row["app"],
                  device_proof=fingerprint(row), seller_id=seller, panel_id=uid,
                  requested_at=rec["created_at"], claimed_at=rec["claimed_at"],
                  confirmed_at=now, confirmed=True))
        tx.update(device, dict(owner_id=seller, seller_choice="confirmed",seller_label=name,
                               choice_digest=firestore.DELETE_FIELD))
        tx.update(session, {"seller_id":seller})
        tx.delete(old)
        return dict(choice="confirmed",seller_name=name)
    return retry_conflict(lambda: repo._run(apply))


def rate_limit(repo, seller, now):
    # Count invalid guesses as well. A bounded counter per verified account.
    doc = auth.ref(repo.client, "app_reseller_attempts", seller)
    def spend(tx):
        row = get(tx, doc)
        minute = now // 60
        used = row.get("used",0) if row.get("minute") == minute else 0
        check(used < 12, "slow_down")
        tx.set(doc, dict(minute=minute, used=used+1))
    repo._run(spend)


def seller_action(repo, session, action, value):
    import catalog_checkout
    check(enabled(), "sales_closed")
    check(action in ("preview","claim") and isinstance(value,str) and len(value)<=20)
    clean = re.sub(r"[- ]","",value.upper().strip()).removeprefix("IVE")
    check(re.fullmatch("["+ALPHABET+"]{10}", clean))
    uid, seller, name = seller_profile(repo.catalog_client, int(repo.clock()), session=session)
    rate_limit(repo, seller, int(repo.clock()))
    key = digest(clean)
    doc = auth.ref(repo.client,CODES,key)
    def apply(tx):
        now = int(repo.clock())
        code = get(tx,doc)
        ident = code.get("installation_id")
        check(isinstance(ident,str) and re.fullmatch("[a-f0-9]{32}",ident))
        row = get(tx,auth.ref(repo.client,"installations",ident))
        check(row.get("id")==ident and row.get("choice_digest")==key
              and row.get("seller_choice")=="pending" and current(code,row,now))
        check(not code.get("seller_id") or code["seller_id"]==seller)
        fresh(repo, tx, row)
        catalog_checkout.verify_link(repo,tx,ident,row,now)
        merchant = seller_ready(repo,tx,seller,now)
        result=dict(app=mp_orders.APPS[row["app"]],suffix=row["mac"][-5:],seller_name=name,
                    expires_at=code["expires_at"])
        if action=="preview":
            return result
        if code.get("seller_id"):
            check(code["merchant"]==merchant and code["label"]==name)
            return dict(result,match=code["match"])
        check(current(code, row, int(repo.clock())))
        match = f"{secrets.randbelow(10000):04d}"
        tx.update(doc,dict(seller_id=seller,panel_id=uid,label=name,merchant=merchant,match=match,
                           challenge=secrets.token_hex(16),claimed_at=now))
        return dict(result,match=match)
    return retry_conflict(lambda: repo._run(apply))


def register(app, client):
    @app.post("/api/clients/reseller-code")
    def reseller_code():
        from commercial_browser_handoff import CommercialBrowserRepository
        from commercial_checkout_http import enabled as checkout_enabled
        header = request.headers.get("Authorization", "")
        if not re.fullmatch("Bearer [A-Za-z0-9_-]{43}", header):
            raise auth.AuthError("Invalid session")
        data = request.get_json(silent=True)
        if not isinstance(data,dict) or set(data)!={"action","code"}:
            return jsonify(error="invalid_request"),400
        worker = app.extensions.get("iveplay_commercial_scheduler")
        if (not worker or not checkout_enabled() or not worker.ready()
                or "iveplay_commercial_checkout" not in app.extensions
                or app.extensions.get("iveplay_catalog_client") is not client):
            return jsonify(error="unavailable"),503
        repo = CommercialBrowserRepository(worker.client,catalog_client=client)
        try:
            return jsonify(seller_action(repo,header[7:],data["action"],data["code"]))
        except ChoiceError as exc:
            return jsonify(error=exc.reason),429 if exc.reason=="slow_down" else 409
        except auth.AuthError:
            return jsonify(error="forbidden"),403
        except Exception:
            return jsonify(error="unavailable"),503
