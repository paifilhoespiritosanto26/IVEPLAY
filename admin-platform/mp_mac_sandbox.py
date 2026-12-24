"""Single-host test checkout. No license writer, balance or production API key."""
import hashlib
import hmac
import json
import os
import re
import sqlite3
import uuid
from contextlib import closing
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from flask import jsonify, request
import mp_mac_preview as catalog

PREFIX = "/api/commercial/mac/mp-"
PATHS = {PREFIX + suffix for suffix in ("test", "test-status", "test-webhook")}
ORDER = re.compile(r"ORDTST[A-Z0-9]{26}")


def enabled(ident=None):
    target = os.getenv("MP_TEST_INSTALLATION", "")
    return bool(catalog.enabled() and os.getenv("IVEPLAY_MP_MAC_SANDBOX") == "yes"
                and re.fullmatch("[a-f0-9]{32}", target)
                and (ident is None or ident == target)
                and re.fullmatch("[0-9]{1,20}", os.getenv("MP_TRIAL_SELLER", ""))
                and os.getenv("MP_TRIAL_TOKEN")
                and len(os.getenv("IVEPLAY_MP_WEBHOOK_SECRET", "")) >= 16
                and os.path.isabs(os.getenv("MP_TEST_DB", "")))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def api(path, payload=None, key=None):
    headers = {"Authorization": "Bearer " + os.environ["MP_TRIAL_TOKEN"]}
    data = None
    if payload:
        headers.update({"X-Idempotency-Key": key, "Content-Type": "application/json"})
        data = json.dumps(payload).encode()
    req = Request("https://api.mercadopago.com" + path, data=data, headers=headers)
    with build_opener(NoRedirect()).open(req, timeout=8) as result:
        return json.loads(result.read(262144))


def database():
    db = sqlite3.connect(os.environ["MP_TEST_DB"], timeout=3)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS mp_test_orders (
        ref TEXT PRIMARY KEY, oid TEXT UNIQUE NOT NULL, seller TEXT NOT NULL,
        amount TEXT NOT NULL, url TEXT NOT NULL, confirmed INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS mp_simulated_receipts (
        oid TEXT PRIMARY KEY, confirmed_at INTEGER NOT NULL)""")
    return db


def valid_url(url, oid):
    if not isinstance(url, str) or not url.isascii() or re.search(r"[\x00-\x20\\]", url):
        return False
    u = urlsplit(url)
    params = parse_qs(u.query, keep_blank_values=True)
    return (u.scheme == "https" and u.netloc == "www.mercadopago.com.br"
            and u.path == "/checkout/v1/redirect" and not u.fragment
            and params.get("order_id") == [oid] and set(params) <= {"order_id","pref_id"}
            and len(params.get("pref_id", [])) <= 1
            and re.fullmatch(r"[a-zA-Z0-9_-]{1,180}", params.get("pref_id", ["ok"])[0]))


def money(value, expected):
    return isinstance(value, str) and re.fullmatch(expected.split(".")[0]+r"(?:\.0{1,2})?", value)


def matches(data, oid, ref, seller, amount):
    return (ORDER.fullmatch(oid) and data.get("id") == oid
            and data.get("live_mode", False) is False
            and str(data.get("user_id")) == seller and data.get("external_reference") == ref
            and data.get("type") == "online" and data.get("currency") == "BRL"
            and money(data.get("total_amount"), amount))


def start(ref, seller, draft):
    with closing(database()) as db:
        row = db.execute("SELECT * FROM mp_test_orders WHERE ref=?", (ref,)).fetchone()
        if not row:
            user = api("/users/me")
            if (str(user.get("id")) != seller or not isinstance(user.get("tags"), list)
                    or "test_user" not in user["tags"]):
                return None
            payload = dict(draft, external_reference=ref, expiration_time="PT1H",
                           payer={"email":"comprador.iveplay@example.com"})
            data = api("/v1/orders", payload, str(uuid.UUID(ref[8:], version=4)))
            oid, url = data.get("id"), data.get("checkout_url")
            if (not isinstance(oid, str) or data.get("status") != "created"
                    or not matches(data, oid, ref, seller, draft["total_amount"])
                    or not valid_url(url, oid)):
                return None
            with db:
                db.execute("""INSERT INTO mp_test_orders(ref,oid,seller,amount,url)
                              VALUES(?,?,?,?,?) ON CONFLICT(ref) DO NOTHING""",
                           (ref, oid, seller, draft["total_amount"], url))
            row = db.execute("SELECT * FROM mp_test_orders WHERE ref=?", (ref,)).fetchone()
        if (not row["confirmed"] and row["seller"] == seller and row["amount"] == draft["total_amount"]
                and valid_url(row["url"], row["oid"])):
            return row["url"]


def signed_order(now):
    ids = request.args.getlist("data.id")
    rid = request.headers.get("x-request-id", "")
    parts = request.headers.get("x-signature", "").split(",")
    fields = dict(p.strip().partition("=")[::2] for p in parts)
    ts = fields.get("ts", "")
    if (len(ids) != 1 or not ORDER.fullmatch(ids[0].upper()) or len(parts) != 2
            or not re.fullmatch("[A-Za-z0-9_-]{1,128}", rid)
            or not re.fullmatch(r"[0-9]{10}(?:[0-9]{3})?", ts)
            or abs(now - int(ts[:10])) > 300
            or not re.fullmatch("[a-f0-9]{64}", fields.get("v1", ""))):
        return None
    message = f"id:{ids[0].lower()};request-id:{rid};ts:{ts};"
    digest = hmac.new(os.environ["IVEPLAY_MP_WEBHOOK_SECRET"].encode(),
                      message.encode(), hashlib.sha256).hexdigest()
    return ids[0].upper() if hmac.compare_digest(digest, fields["v1"]) else None


def receive(now):
    oid = signed_order(now)
    if not oid:
        return "", 401
    event = request.get_json(silent=True)
    seller = os.environ["MP_TRIAL_SELLER"]
    if (not isinstance(event, dict) or event.get("live_mode") is not False
            or event.get("type") != "order" or str(event.get("user_id")) != seller
            or not isinstance(event.get("data"), dict) or event["data"].get("id") != oid):
        return "", 422
    if event.get("action") != "order.processed":
        return "", 204
    with closing(database()) as db:
        row = db.execute("SELECT * FROM mp_test_orders WHERE oid=? AND seller=?", (oid,seller)).fetchone()
        if not row:
            return "", 503
        if row["confirmed"]:
            return "", 204
        data = api("/v1/orders/" + oid)
        if (not matches(data, oid, row["ref"], seller, row["amount"])
                or data.get("status") != "processed" or data.get("status_detail") != "accredited"
                or not money(data.get("total_paid_amount"), row["amount"])
                or data.get("refunds") or (data.get("transactions") or {}).get("refunds")
                or str(data.get("refunded_amount", 0)) not in ("0","0.0","0.00")):
            return "", 409
        with db:
            db.execute("INSERT OR IGNORE INTO mp_simulated_receipts VALUES(?,?)", (oid, now))
            db.execute("UPDATE mp_test_orders SET confirmed=1 WHERE oid=? AND confirmed=0", (oid,))
    return "", 204


def register(app, repository, body, ident, bearer, clock):
    @app.post(PREFIX+"test-webhook")
    def mp_test_webhook():
        if not enabled():
            return "", 404
        try:
            return receive(int(clock()))
        except Exception:
            return "", 503

    @app.post(PREFIX+"test")
    @app.post(PREFIX+"test-status")
    def mp_test_order():
        if not enabled():
            return "", 404
        data = body(("installation_id","plan_months"))
        device_id = ident(data["installation_id"])
        if not enabled(device_id):
            return "", 403
        key = bearer(r"[A-Za-z0-9_-]{43}")
        months = data["plan_months"]
        from mp_mac_binding import snapshot
        now = int(clock())
        seller = os.environ["MP_TRIAL_SELLER"]
        ref, product, expiry, days, operation = snapshot(repository, device_id, key, months, now, seller)
        result = dict(mode="test", access_granted=False, plan_months=months)
        try:
            if request.path.endswith("-status"):
                with closing(database()) as db:
                    row = db.execute("""SELECT r.confirmed_at FROM mp_test_orders o
                        JOIN mp_simulated_receipts r ON o.oid=r.oid
                        WHERE o.ref=? AND o.seller=? AND o.confirmed=1""", (ref, seller)).fetchone()
                if not row:
                    return jsonify(**result, simulated_active=False)
                until = max(row["confirmed_at"], expiry) + days * 86400
                return jsonify(**result, simulated_active=until>now, simulated_expires_at=until,
                               simulated_operation=operation, duration_days=days, app=product)
            draft = catalog.build_draft(product, months)
            url = start(ref, seller, draft)
            if url:
                return jsonify(**result, checkout_url=url)
        except Exception:
            return jsonify(error="test_unavailable"), 503
        return jsonify(error="test_unavailable"), 409
