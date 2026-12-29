"""Authenticated player requests. Only a founder can issue an order in Sigma."""
import base64
import hashlib
import hmac
import re
import os
import secrets
import time
import founder_details
from cryptography.hazmat.primitives import serialization, hashes
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from flask import jsonify, request
from google.cloud import firestore
import firestore_auth as auth
import firestore_devices as devices
from streaming_center import orders, payload, valid
from sigma_fsplay import trial_hours
from sigma_panel import duration_available, confirm_duration

APPS = {"original": "Original", "pro": "Pro", "premium": "Premium", "ultra_hd": "Ultra HD"}
PRICES = {"trial": 0, "calendar": 2500}


def device_public_key(encoded):
    valid(isinstance(encoded, str) and 320 <= len(encoded) <= 460)
    from cryptography.exceptions import UnsupportedAlgorithm
    try:
        key = serialization.load_der_public_key(base64.b64decode(encoded, validate=True))
    except UnsupportedAlgorithm as exc:
        raise ValueError("Invalid key") from exc
    valid(isinstance(key, rsa.RSAPublicKey) and key.key_size == 2048 and key.public_numbers().e == 65537)
    return key


def envelope(public, order, url):
    # Android Keystore OAEP uses SHA-1 for MGF1 on API 23+.
    aes = AESGCM.generate_key(bit_length=256)
    nonce = os.urandom(12)
    wrapped = public.encrypt(aes, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()),
                                                algorithm=hashes.SHA256(), label=None))
    encrypted = AESGCM(aes).encrypt(nonce, url.encode(), order.encode("ascii"))
    return base64.b64encode(wrapped + nonce + encrypted).decode("ascii")


def commercial_device(owner, actor, ident, binding, now):
    """Commercial fallback is read only and limited to the existing pinned founder pair."""
    import catalog_checkout
    from commercial_browser_handoff import CommercialBrowserRepository
    from commercial_checkout_http import enabled
    from founder_sale_inbox import binding as seller_for
    from flask import current_app
    from mac_license_transition_preflight import MacTransitionError
    seller = seller_for(owner, actor)
    worker = current_app.extensions.get("iveplay_commercial_scheduler")
    valid(seller and worker and enabled() and "iveplay_commercial_checkout" in current_app.extensions)
    valid(os.environ.get("IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED") == "yes")
    client = worker.client
    repo = CommercialBrowserRepository(client, catalog_client=current_app.extensions.get("iveplay_catalog_client"))

    def read(tx):
        row = auth.ref(client, "installations", ident).get(transaction=tx).to_dict() or {}
        valid(hmac.compare_digest(row.get("key_hash", ""), binding))
        # A verified reseller app license qualifies the player, without changing
        # the separate founder-owned streaming service or its payment destination.
        assigned = (row.get("source") == catalog_checkout.SOURCE and row.get("seller_choice") == "confirmed")
        valid((row.get("owner_id") == seller or assigned) and row.get("license_kind") == "paid")
        valid(row.get("blocked") is False and not any(row.get(k) for k in
              ("retired", "archived_at", "recovery_pending")))
        valid(row.get("app") in APPS and devices.state(row, now)["active"])
        catalog_checkout.verify_link(repo, tx, ident, row, now)
        root = auth.ref(client, "system", "super_admin").get(transaction=tx).to_dict() or {}
        valid(root.get("account_id") == seller)
        valid(auth.account_chain(client, tx, seller, now)[seller].get("source") == "commercial_bootstrap_v1")
        return {field: row[field] for field in ("app", "mac", "key_hash")}

    try:
        return repo._run(read)
    except (MacTransitionError, devices.DeviceError) as exc:
        raise ValueError("Unavailable") from exc


def eligible(db, tx, ident, binding, now):
    # A missing seller on a direct catalog registration means the founder.
    # Never redirect another seller's customer or grant an app license here.
    valid(isinstance(ident, str) and re.fullmatch("[0-9a-f]{32}", ident))
    valid(isinstance(binding, str) and re.fullmatch("[0-9a-f]{64}", binding))
    local = auth.ref(db, "installations", ident).get(transaction=tx).to_dict()
    if local:
        valid(hmac.compare_digest(local.get("key_hash", ""), binding))
        valid(local.get("blocked") is False and not any(local.get(k) for k in
              ("retired", "archived_at", "recovery_pending")))
        valid(local.get("app") in APPS)
    root = auth.ref(db, "system", "super_admin").get(transaction=tx).to_dict() or {}
    owner = root.get("account_id")
    valid(owner and (not local or local.get("owner_id") in (None, owner)))
    actor = auth.account_chain(db, tx, owner, now)[owner]
    if local and devices.state(local, now)["active"]:
        return owner, local
    paid = commercial_device(owner, actor, ident, binding, now)
    valid(not local or (local["app"], local["mac"]) == (paid["app"], paid["mac"]))
    return owner, paid


def mailbox(db, ident, kind):
    return db.collection("stream_mailboxes").document(ident + "_" + kind)


def before_issue(db, tx, owner, row, key, now):
    if not row.get("mobile"):
        return None
    ident = row["installation"]
    box = mailbox(db, ident, row["kind"])
    msg = box.get(transaction=tx).to_dict() or {}
    valid(msg.get("order") == key and msg.get("owner") == owner)
    founder, device = eligible(db, tx, ident, msg["binding"], now)
    valid(founder == owner and row["mac"] == device["mac"])
    valid(row["app"] == APPS[device["app"]])
    return box, device_public_key(msg["public"])


def retry_trial(db, tx, data, owner, msg, row, now, new_key=None):
    """A scoped operator confirmation only enables the player's next explicit request."""
    import stream_auto
    scope = re.fullmatch(r"([0-9]{10}):([a-f0-9]{64})", os.getenv("IVEPLAY_RETRY_TRIAL", ""))
    created, started = row.get("created_at"), row.get("sigma_started")
    closed = row.get("closed_at")
    cancelled = row.get("state") == "cancelled"
    if (not scope or not 0 < int(scope[1]) - now <= 72 * 3600
            or not hmac.compare_digest(scope[2], devices.digest(data["app"] + ":" + data["mac"]))
            or not stream_auto.enabled(True) or row.get("mobile") is not True
            or row.get("automatic") is not True or row.get("paid") is not False
            or row.get("stage") != "review" or row.get("sigma_state") != "review"
            or row.get("sigma_step") != "request" or row.get("sigma_error") != "provider"
            or row.get("sigma_http") != 400 or row.get("cents") != 0 or row.get("sigma_cost") != 0
            or not re.fullmatch("[A-Za-z0-9_-]{1,128}", row.get("sigma_package") or "")
            or type(created) is not int or type(started) is not int
            or not now - 72 * 3600 <= created <= started <= now
            or row.get("state") not in ("pending","cancelled")
            or (cancelled and (type(closed) is not int or not started <= closed <= now))
            or (not cancelled and "closed_at" in row)
            or "sealed" in msg or any(k in row for k in (
                "sigma_customer", "sigma_expiry", "expires_at", "sealed",
                "previous_trial_package", "trial_retry_at", "replaced_by"))):
        return None
    key = msg["order"]
    target = "|".join([row["app"], row["mac"], "trial"])
    guard = db.collection("stream_desks").document(owner).collection("sigma_claims").document(
        hashlib.sha256(target.encode()).hexdigest())
    review = db.collection("stream_order_reviews").document(key)
    if (guard.get(transaction=tx).to_dict() != dict(order=key, expires_at=0)
            or review.get(transaction=tx).to_dict() != dict(owner=owner, created=created)
            or db.collection(stream_auto.QUEUE).document(key).get(transaction=tx).exists):
        return None
    # A single owner-approved retry may quote a different native package.
    # It still needs a new, explicit confirmation from the same player.
    hours = os.getenv("IVEPLAY_RETRY_TRIAL_HOURS") or str(trial_hours())
    if (hours not in ("3","4") or ("trial_hours" not in data and hours != "4")
            or not duration_available(int(hours))):
        return dict(status="unavailable")
    if data["action"] == "status":
        return dict(status="available",trial_hours=int(hours))
    if data.get("trial_hours","4") != hours:
        return dict(status="unavailable")
    valid(data["action"] == "request" and data["public"] == msg.get("public"))
    device_public_key(data["public"])
    if cancelled:
        # A reconciled cancellation remains closed. A new client confirmation
        # can replace only the scoped, refused, zero-cost claim, exactly once.
        valid(new_key and new_key != key)
        stream_auto.queue(db,tx,new_key,owner,data,guard,now)
        tx.create(orders(db,owner).document(new_key),dict(
            name="Pedido pelo app", app=row["app"], mac=row["mac"], kind="trial",
            state="pending", cents=0, installation=row["installation"], mobile=True,
            automatic=True, created_at=now, stage="new", trial_hours=int(hours),
            replaces=key, trial_retry_at=now, previous_trial_package=row["sigma_package"],
            previous_trial_started=started, previous_trial_http=row["sigma_http"]))
        tx.update(orders(db,owner).document(key),dict(replaced_by=new_key))
        tx.update(mailbox(db,row["installation"],"trial"),dict(order=new_key))
        return dict(status="preparing",job=(owner,new_key),trial_hours=int(hours))
    # Keep the original order, mailbox and claim. Only the job clock restarts.
    stream_auto.queue(db, tx, key, owner, data, guard, now)
    tx.update(orders(db, owner).document(key), dict(
        stage="new", sigma_state=None, trial_retry_at=now, trial_hours=int(hours),
        previous_trial_package=row["sigma_package"], previous_trial_started=started,
        previous_trial_http=row["sigma_http"]))
    tx.delete(review)
    return dict(status="preparing", job=(owner, key),trial_hours=int(hours))


def process(db, tx, data, secret, now, order_id):
    import stream_auto
    ident, kind = data["id"], data["kind"]
    auto = data.get("flow") == "auto1"
    devices.validate_key(secret)
    owner, device = eligible(db, tx, ident, devices.digest(secret), now)
    valid(device["app"] == data["app"] and device["mac"] == data["mac"])
    box = mailbox(db, ident, kind)
    msg = box.get(transaction=tx).to_dict() or {}
    queue = orders(db, owner)
    reply = dict(app=device["app"], mac=device["mac"], kind=kind, cents=PRICES[kind])
    # Legacy players can only display a four-hour confirmation. Existing
    # deliveries and jobs remain readable regardless of the current offer.
    offer_changed = False
    if kind == "trial":
        hours = trial_hours()
        dynamic = "trial_hours" in data
        if dynamic:
            reply["trial_hours"] = hours
        if data["action"] == "request":
            offer_changed = data.get("trial_hours", "4") != str(hours)
        elif not dynamic:
            offer_changed = hours != 4
    if msg:
        valid(msg["owner"] == owner and msg["binding"] == device["key_hash"])
        current = queue.document(msg["order"]).get(transaction=tx).to_dict() or {}
        valid(current.get("installation") == ident and current.get("mac") == device["mac"]
              and current.get("kind") == kind and current.get("app") == APPS[device["app"]])
        if ("trial_hours" in reply and current["state"] != "cancelled"
                and current.get("trial_hours") in (3,4)):
            reply["trial_hours"] = current["trial_hours"]
        if (auto and kind == "trial" and current.get("stage") == "review"
                and current.get("state") in ("pending","cancelled")):
            retry = retry_trial(db, tx, data, owner, msg, current, now, order_id)
            if retry:
                return dict(reply, **retry), None
        if current["state"] == "pending" and current.get("automatic"):
            return dict(reply, status="preparing", job=(owner,msg["order"])), None
        if current["state"] == "pending":
            return dict(reply, status="pending"), None
        if current["state"] == "done" and current["expires_at"] > now:
            if "sealed" in msg:
                return dict(reply, status="ready", order=msg["order"], sealed=msg["sealed"],
                            expires=current["expires_at"]), None
            return dict(reply, status="manual"), None
        if current["state"] == "done" and kind == "trial":
            return dict(reply, status="used"), None
    if (offer_changed or (kind == "trial" and not duration_available(hours))
            or (auto and not stream_auto.enabled(kind == "trial"))):
        return dict(reply,status="unavailable"),None
    if data["action"] == "status":
        return dict(reply, status="available" if not msg else
                    ("cancelled" if current["state"] == "cancelled" else "expired")), None
    target = "|".join([APPS[device["app"]], device["mac"], "trial" if kind == "trial" else "subscription"])
    guard = db.collection("stream_desks").document(owner).collection("sigma_claims").document(
        hashlib.sha256(target.encode()).hexdigest())
    claim = guard.get(transaction=tx).to_dict()
    if claim and (kind == "trial" or not 0 < claim.get("expires_at", 0) <= now):
        return dict(reply, status="used" if kind == "trial" else "existing"), None
    valid(os.environ.get("SIGMA_API_TOKEN"))
    device_public_key(data["public"])
    if auto:
        stream_auto.queue(db,tx,order_id,owner,data,guard,now)
    tx.set(box, dict(order=order_id, owner=owner, public=data["public"], binding=device["key_hash"]))
    tx.create(queue.document(order_id), dict(name="Pedido pelo app", app=APPS[device["app"]],
              mac=device["mac"], kind=kind, state="pending", cents=PRICES[kind],
              installation=ident, mobile=True, created_at=now,
              **(dict(trial_hours=hours) if kind == "trial" else {}),
              **(dict(automatic=True,stage="new") if auto else {})))
    if auto:
        return dict(reply, status="preparing", job=(owner,order_id)), None
    inbox = db.collection("notification_inboxes").document(owner).collection("items")
    tx.create(inbox.document("stream_" + order_id), dict(
        title="Pedido pelo aplicativo", body="Abra Streaming → Pendentes para atender.",
        category="sales", created_at=now, read=False, push_pending=False))
    return dict(reply, status="pending"), owner


def register(app, db):
    from collections import OrderedDict
    from threading import Lock
    attempts = OrderedDict()
    lock = Lock()
    devices_in_flight = [Lock() for _ in range(64)]

    def admit(source):
        # Bound request floods before any database access. No forwarded IP trust.
        slot = int(time.monotonic() // 60)
        with lock:
            previous, count = attempts.pop(source, (slot, 0))
            count = count + 1 if previous == slot else 1
            attempts[source] = (slot, count)
            if len(attempts) > 2048:
                attempts.popitem(last=False)
            return count <= 120

    @app.post("/api/streaming/mobile")
    def stream_mobile():
        data = payload()
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise auth.AuthError("Missing proof")
        valid(data.get("action") in ("request", "status") and data.get("kind") in ("trial", "calendar"))
        fields = {"id", "app", "mac", "kind", "action"}
        if data.get("flow")=="auto1":
            fields.add("flow")
            if data["kind"]=="trial" and "trial_hours" in data:
                fields.add("trial_hours")
                valid(data["trial_hours"] in (("0",) if data["action"]=="status" else ("3","4")))
            if data["kind"]=="calendar" and data["action"]=="request":
                fields.add("email")
                email=data.get("email")
                valid(isinstance(email,str) and len(email)<=254 and
                      re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+",email))
        valid(set(data) == (fields | {"public"} if data["action"] == "request" else fields))
        valid(all(isinstance(value, str) for value in data.values()))
        if not admit(request.remote_addr):
            return jsonify(error="Aguarde antes de consultar."), 429
        order = f"{time.time_ns():016x}" + secrets.token_hex(8)

        @firestore.transactional
        def run(tx):
            return process(db, tx, data, header[7:], int(time.time()), order)

        with devices_in_flight[hash((data["id"],data["kind"])) % len(devices_in_flight)]:
            result, notify = run(db.transaction())
        if (data["kind"] == "trial" and data["action"] == "status" and data.get("flow") == "auto1"
                and result.get("status") in ("available","expired","cancelled")
                and not confirm_duration(result.get("trial_hours",4))):
            result.update(status="unavailable")
        job = result.pop("job",None)
        if job:
            from stream_auto import respond
            state = respond(db,*job,data.get("email"))
            result.update(state)
            if state["status"]=="preparing":
                # Reauthorize the device before returning any freshly sealed delivery.
                check = dict(data,action="status")
                @firestore.transactional
                def reread(tx):
                    return process(db,tx,check,header[7:],int(time.time()),order)[0]
                refreshed = reread(db.transaction())
                if refreshed.get("status")=="ready":
                    result=refreshed
        if notify:
            try:
                from notification_fcm import send_notice
                send_notice(db, notify, "sales", notice_kind="stream_request",
                            details=founder_details.snapshot(data, int(time.time())))
            except Exception:
                app.logger.warning("stream_mobile_notice_failed")
        return jsonify(result)
