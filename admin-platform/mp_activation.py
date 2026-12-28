"""Commercial checkout. Never authorize an installation from browser or webhook fields."""
import hashlib
import os
import re
import secrets

import mp_orders as mp
import mp_credits
import mp_pix
from mp_merchants import check_owner, authorized_api
from mp_orders import require


def enabled(env):
    return (env.get("IVEPLAY_MP_FOUNDER_CHECKOUT") == "yes"
            and env.get("MP_PRODUCTION_ACCESS_TOKEN", "").startswith("APP_USR-")
            and len(env.get("MP_PRODUCTION_WEBHOOK_SECRET", "")) >= 16
            and bool(re.fullmatch("[1-9][0-9]{0,19}", env.get("MP_PRODUCTION_SELLER_ID", ""))))


def doc(repo, name, key):
    return repo.client.collection(name).document(key)


def read(ref, tx):
    return ref.get(transaction=tx).to_dict() or {}


def snapshot(repo, tx, ident, device, now, merchant_id, *, receipt=False):
    seller = device["owner_id"] if receipt else repo._seller(tx, device, now)
    check_owner(repo, tx, seller, merchant_id)
    require(device.get("owner_id") == seller and device.get("blocked") is False
            and not any(device.get(f) for f in ("archived_at", "retired", "recovery_pending"))
            and device.get("app") in mp.APPS
            and re.fullmatch("[0-9a-f]{64}", device.get("key_hash") or "")
            and re.fullmatch("(?:[A-Fa-f0-9]{2}:){5}[A-Fa-f0-9]{2}", device.get("mac") or ""))
    pilot = os.environ.get("IVEPLAY_MP_PILOT_MAC", "")
    require(not pilot or pilot.upper() == device["mac"].upper())
    kind, expiry, start = (device.get(k) for k in ("license_kind", "expires_at", "trial_started_at"))
    require(kind in (None, "unknown", "trial", "paid")
            and (expiry is None or type(expiry) is int and expiry >= 0)
            and (start is None or type(start) is int and 0 < start <= now)
            and (kind not in ("trial", "paid") or expiry is not None)
            and (kind in ("trial", "paid") or expiry is None and start is None))
    require(not read(doc(repo, "commercial_mac_pending", ident), tx))
    return dict(installation_id=ident, seller_id=seller, app=device["app"], mac=device["mac"],
                key_hash=device["key_hash"], kind=kind, expiry=expiry, start=start)


def session_ref(repo, token):
    return doc(repo, "mp_mac_sessions", hashlib.sha256(token.encode()).hexdigest())


def begin(repo, ident, token, months, email, seller, now, call=mp.api, *, pix=False):
    reference = "iveplay-" + secrets.token_hex(16)
    mp.draft("original", months, email, reference)
    signature = hashlib.sha256(email.encode()).hexdigest()
    pending = doc(repo, "mp_mac_pending", ident)

    def reserve(tx):
        device = repo._device(tx, ident, token)
        # The same installation document serializes checkout with code creation,
        # confirmation or cancellation, even across two browser tabs.
        require(device.get("seller_choice") in (None, "open", "direct", "confirmed"))
        binding = snapshot(repo, tx, ident, device, now, seller)
        session = session_ref(repo, token)
        previous_session = read(session, tx)
        previous = read(pending, tx)
        if previous_session and previous_session != previous:
            old = read(doc(repo, "mp_mac_orders", previous_session["reference"]), tx)
            require(old.get("status") == "closed")
        if previous:
            ref = previous["reference"]
            row = read(doc(repo, "mp_mac_orders", ref), tx)
            require(row["binding"] == binding and row["seller"] == seller)
            # Old redirect attempts without an order binding never exposed a checkout link.
            replace = (pix and row["status"] == "reserved" and not row.get("pix")
                       and not row.get("oid") and not row.get("held_credits"))
            if not replace:
                require(row["months"] == months and row["email_hash"] == signature
                        and row["status"] in ("reserved","bound") and now < row["created"] + 3600
                        and (row["status"]=="bound" or bool(row.get("pix"))==pix))
                tx.set(session, previous)
                return ref, row
        _, balance, holds, cost = mp_credits.wallet(repo, tx, binding["seller_id"], now)
        require(balance - holds >= cost)
        row = dict(binding=binding, seller=seller, months=months, email_hash=signature,
                   created=now, status="reserved", pix=pix)
        if device.get("seller_choice") == "open":
            tx.update(doc(repo, "installations", ident), {"seller_choice":"direct"})
        tx.create(doc(repo, "mp_mac_orders", reference), row)
        if previous:
            tx.update(doc(repo,"mp_mac_orders",ref),{"status":"closed"})
        tx.set(pending, {"reference": reference})
        tx.set(session, {"reference": reference})
        return reference, row

    ref, row = repo._run(reserve)
    if row["status"] == "bound":
        return row["oid"], {} if pix or row.get("pix") else mp.checkout_link(row["oid"])
    call = authorized_api(row["binding"]["seller_id"], seller, call, repo.client)
    oid, url = (mp_pix.create if pix else mp.create)(seller, row["binding"]["app"], months, email, ref, call)

    def bind(tx):
        device = repo._device(tx, ident, token)
        require(snapshot(repo, tx, ident, device, now, seller) == row["binding"])
        order = doc(repo, "mp_mac_orders", ref)
        index = doc(repo, "mp_mac_index", oid)
        current = read(order, tx)
        require(read(pending, tx) == {"reference": ref})
        if current == dict(row, status="bound", oid=oid, held_credits=current.get("held_credits")):
            require(read(index, tx) == {"reference": ref})
            return
        require(current == row)
        held = mp_credits.hold(repo, tx, row["binding"], now)
        tx.create(index, {"reference": ref})
        tx.update(order, dict(status="bound", oid=oid, held_credits=held))
    repo._run(bind)
    return oid, url


def reconcile(repo, oid, seller, now, call=mp.api, event=None, *, details=None):
    """Read only server-bound orders. Provider calls stay outside transaction retries."""
    index = doc(repo, "mp_mac_index", oid)

    def lookup(tx):
        ref = read(index, tx).get("reference")
        if not ref:
            return None, None
        require(re.fullmatch("iveplay-[0-9a-f]{32}", ref))
        row = read(doc(repo, "mp_mac_orders", ref), tx)
        require(row["seller"] == seller and row["oid"] == oid)
        return ref, row

    ref, row = repo._run(lookup)
    if not ref:
        return "unbound"
    months = row["months"]
    call = authorized_api(row["binding"]["seller_id"], seller, call, repo.client)
    pix = row.get("pix") is True
    evidence = mp.inspect_order(oid, seller, ref, months, call, pix=pix)
    if pix and details is not None and evidence["status"] == "pending" and now < row["created"] + 3600:
        details.update({k:evidence[k] for k in ("pix_code","pix_image") if k in evidence})
    binding = row["binding"]
    ident = binding["installation_id"]
    require(re.fullmatch("[0-9a-f]{32}", ident))
    from mac_license_transition_preflight import BASE_PLANS
    days, cents = BASE_PLANS[months]
    require(mp.PLANS[months] == cents)

    from mp_finance import resolve
    amounts = resolve(evidence, call, seller, ref, cents, pix=pix) if evidence["status"] == "paid" else {}
    if pix and evidence["status"] == "paid" and amounts.get("settlement") != "verified":
        raise mp.Unavailable("Pix payment requires independent verification")
    if amounts.get("settlement") == "review" and row["status"] != "fulfilled":
        raise mp.Unavailable("Payment requires review")

    def settle(tx):
        current_ref, current = lookup(tx)
        require(current_ref == ref and current["binding"] == binding and current["months"] == months)
        order = doc(repo, "mp_mac_orders", ref)
        pending = doc(repo, "mp_mac_pending", ident)
        device_ref = doc(repo, "installations", ident)
        if event:
            notice = doc(repo, "mp_production_notifications", event)
            msg = read(notice, tx)
            require(msg["seller"] == seller and msg["resource"] == oid and msg["topic"] == "order")
        status = evidence["status"]
        if current["status"] == "closed" and status == "closed":
            return "closed"
        if current["status"] == "fulfilled":
            # A later refund or dispute requires separate financial reconciliation.
            status = ("fulfilled" if status == "paid" and
                      current["payment"] == evidence["payment"] else "review")
            receipt = doc(repo, "mp_mac_receipts", current["payment"])
            prior = read(receipt, tx)
            require(prior.get("order_id") == oid and prior.get("external_reference") == ref)
            if current.get("review_required") or amounts.get("settlement") == "review":
                status = "review"
            if status == "review":
                tx.update(order, {"review_required": True})
                tx.update(receipt, {"settlement":"review"})
            elif prior["settlement"] == "pending_reconciliation" and amounts["settlement"] == "verified":
                tx.create(doc(repo,"mp_payment_index",amounts["provider_payment_id"]), {"order_id":oid})
                tx.update(receipt, amounts)
            elif prior["settlement"] == amounts["settlement"] == "verified":
                require(all(prior[k] == v for k,v in amounts.items()))
        else:
            require(current["status"] == "bound" and read(pending, tx) == {"reference": ref})
            if status == "paid":
                device = read(device_ref, tx)
                # Payment notifications have no browser session. Recheck the
                # commercial assignment proof inside the settlement transaction.
                if device.get("seller_choice") == "confirmed":
                    from reseller_codes import confirmed_owner
                    expected = dict(device, id=ident, owner_id=os.environ["IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID"])
                    require(confirmed_owner(repo, tx, expected) == binding["seller_id"])
                require(snapshot(repo, tx, ident, device, now, seller) == binding)
                payment = evidence["payment"]
                expiry = max(now, binding["expiry"] or 0) + days * 86400
                debit = mp_credits.commit(repo, tx, current, payment, now, expiry, days, cents)
                # A sale is recorded gross. Never assume zero fees or create a second payout.
                if amounts["settlement"] == "verified":
                    tx.create(doc(repo,"mp_payment_index",amounts["provider_payment_id"]), {"order_id":oid})
                tx.create(doc(repo, "mp_mac_receipts", payment),
                          dict(provider="mercadopago", environment="production",
                               order_id=oid, external_reference=ref, payment_id=payment,
                               seller_id=binding["seller_id"], installation_id=ident,
                               plan_months=months, gross_cents=cents, currency="BRL",
                               verified_at=now, expires_at=expiry, **debit, **amounts))
                tx.update(device_ref, dict(license_kind="paid", expires_at=expiry,
                                           trial_started_at=binding["start"] or now,
                                           last_plan_months=months))
                tx.update(order, dict(status="fulfilled", payment=payment, fulfilled_at=now,
                                      expires_at=expiry, held_credits=0, **debit))
                tx.delete(pending)
                status = "fulfilled"
            elif status == "closed":
                mp_credits.release(repo, tx, current)
                tx.update(order, {"status": "closed", "held_credits":0})
                tx.delete(pending)
        if event:
            tx.update(notice, dict(status=status, checked_at=now))
        return status
    # A concurrent webhook and a portal poll can contend during a *read*.
    # Firestore retries commit conflicts, but not all aborted transaction reads.
    # Retry only the DB settlement, never the provider request or the notification.
    from google.api_core.exceptions import Aborted
    try:
        result = repo._run(settle)
    except (Aborted, ValueError) as exc:
        # After exhausted commit retries the SDK wraps the last Aborted.
        if not isinstance(exc, Aborted) and not isinstance(exc.__cause__, Aborted):
            raise
        from time import sleep
        sleep(0.1 + secrets.randbelow(200) / 1000)
        result = repo._run(settle)
    # Outside transaction retries. The private inbox key also deduplicates concurrent confirmations.
    if result == "fulfilled" and row["status"] != "fulfilled":
        try:
            from mp_sale_notice import deliver
            deliver(repo.client, binding["seller_id"], oid, now)
        except Exception as exc:
            import logging
            logging.warning("mp_sale_notice_failed type=%s", type(exc).__name__)
    return result


def portal(repo, ident, token, seller, now, call=mp.api):
    def lookup(tx):
        device = repo._device(tx, ident, token)
        prior = read(session_ref(repo, token), tx)
        old = read(doc(repo, "mp_mac_orders", prior["reference"]), tx) if prior else {}
        fulfilled = old.get("status") == "fulfilled"
        binding = snapshot(repo, tx, ident, device, now, seller, receipt=fulfilled)
        pending = read(doc(repo, "mp_mac_pending", ident), tx)
        info = dict(app=mp.APPS[binding["app"]], mac=binding["mac"])
        if device.get("seller_choice") in ("open", "pending", "confirmed"):
            from reseller_codes import portal_view
            info.update(portal_view(repo, tx, device, now))
        if fulfilled:
            require(old["seller"] == seller and old["binding"]["installation_id"] == ident
                    and old["binding"]["key_hash"] == binding["key_hash"]
                    and old["binding"]["seller_id"] == binding["seller_id"]
                    and old["binding"]["mac"] == binding["mac"]
                    and old["binding"]["app"] == binding["app"]
                    and binding["kind"] == "paid" and binding["expiry"] == old["expires_at"]
                    and not old.get("review_required"))
            return info, old
        if not pending:
            return info, None
        row = read(doc(repo, "mp_mac_orders", pending["reference"]), tx)
        require(row["binding"] == binding and row["seller"] == seller)
        tx.set(session_ref(repo, token), pending)
        return info, row

    info, row = repo._run(lookup)
    if not row:
        return dict(info, status="ready")
    if row["status"] == "fulfilled":
        return dict(info, status="fulfilled", months=row["months"])
    if row["status"] == "reserved":
        if not row.get("pix"):
            return dict(info, status="ready")
        require(now < row["created"] + 3600)
        return dict(info, status="reserved", months=row["months"])
    require(row["status"] == "bound")
    status = reconcile(repo, row["oid"], seller, now, call, details=info)
    if not row.get("pix") and status == "pending" and now < row["created"] + 3600:
        info["checkout_url"] = mp.checkout_link(row["oid"])
    return dict(info, status=status, months=row["months"])
