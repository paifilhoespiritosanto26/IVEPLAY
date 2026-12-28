"""Read-only diagnostics for the authenticated, pinned panel founder."""
import threading
import time

from flask import jsonify, request
from google.cloud import firestore

import firestore_auth as auth
import firestore_devices as devices
from founder_sale_inbox import binding, pinned


class RecentReads:
    """Keep only the last non-identifying service outcome in this worker."""
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._last = None

    def record(self, code, retry=None):
        if code != 200 and code != 429 and code < 500:
            return
        try:
            delay = max(0, min(3600, int(retry)))
        except (ValueError, TypeError):
            delay = 0
        with self._lock:
            self._last = self._clock(), code, delay

    def snapshot(self):
        with self._lock:
            if self._last:
                when, code, delay = self._last
                age = int(self._clock() - when)
                if 0 <= age < max(300, delay):
                    return dict(code=code, seconds_ago=age, retry_seconds=max(0, delay - age))


def observe(panel, device):
    recent = RecentReads()
    panel.extensions["rescue_device"] = device.extensions.get("catalog_limits"), recent

    @device.after_request
    def observe_response(response):
        if request.endpoint == "status" and request.method == "GET":
            recent.record(response.status_code, response.headers.get("Retry-After"))
        return response


def read_license(db, seller, now):
    """Use the same local entitlement calculation as a player. No device key or order."""
    from commercial_resellers import owner_valid
    if not seller or not owner_valid(db, seller):
        return "unverified"
    fields = ["app", "mac", "owner_id", "license_kind", "expires_at", "blocked",
              "archived_at", "retired", "recovery_pending"]
    query = db.collection("installations").where("owner_id", "==", seller).select(fields).limit(25)
    for doc in query.stream(timeout=4, retry=None):
        row = doc.to_dict() or {}
        if (row.get("owner_id") != seller or row.get("license_kind") != "paid"
                or row.get("app") not in devices.APPS or not row.get("mac")
                or row.get("blocked") is not False or type(row.get("expires_at")) is not int
                or any(row.get(k) for k in ("archived_at", "retired", "recovery_pending"))):
            continue
        if devices.state(row, now)["active"]:
            return "active_sample"
    return "no_sample"


def diagnose(app, client, seller):
    now = int(time.time())
    limits, recent = app.extensions.get("rescue_device", (None, None))
    result = dict(checked_at=now, last_read=recent.snapshot() if recent else None,
                  admission="unavailable", retry_seconds=0, license="unavailable")
    if limits and app.extensions.get("iveplay_catalog_client") is client:
        try:
            result["admission"], result["retry_seconds"] = limits.status_capacity()
        except Exception:
            pass  # A failed read must not look like a valid empty quota.
    worker = app.extensions.get("iveplay_commercial_scheduler")
    commercial = app.extensions.get("iveplay_commercial_checkout")
    try:
        if worker and commercial and worker.ready() and commercial.extensions.get("iveplay_catalog_status"):
            result["license"] = read_license(worker.client, seller, now)
    except Exception:
        pass  # Only return the fixed vocabulary, never provider or customer data.
    return result


def register(app, client):
    @app.get("/api/founder/rescue/history")
    @app.get("/api/founder/rescue")
    def rescue():
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header) != 50:
            raise auth.AuthError("Invalid session")
        if request.args or request.content_length:
            return jsonify(error="invalid_request"), 400

        @firestore.transactional
        def authorize(tx):
            uid, actor = auth.session_actor(client, tx, header[7:], int(time.time()))
            if (actor.get("role") != "super_admin" or actor.get("parent_id") is not None
                    or actor.get("source") == "hosted_panel_sandbox_login" or not pinned(client, uid, tx)):
                raise auth.AuthError("Forbidden")
            return binding(uid, actor)

        try:
            seller = authorize(client.transaction(read_only=True, max_attempts=2))
        except auth.AuthError:
            raise
        except Exception:
            return jsonify(error="unavailable"), 503
        if request.path.endswith("/history"):
            monitor = app.extensions.get("panel_monitor")
            response = jsonify(monitor.report(private=True) if monitor else {"state":"unavailable"})
        else:
            response = jsonify(diagnose(app, client, seller))
        response.headers["Cache-Control"] = "private, no-store"
        return response
