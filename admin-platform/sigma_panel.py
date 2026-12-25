"""Founder-only, read-only FSPLAY balance. No provider responses in logs."""
import logging
import os
import threading
import time

from flask import jsonify, request
from drive_founder_access import authorize_drive_session
from firestore_auth import AuthError
from sigma_fsplay import balance, SigmaError

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_cached = None
_until = 0


def snapshot():
    global _cached, _until
    with _lock:
        if _cached is not None and time.monotonic() < _until:
            return _cached
        ttl = 30
        try:
            amount, _ = balance()
            value = dict(status="connected", credits=amount, checked_at=int(time.time()))
        except SigmaError as exc:
            status = {401:"token",402:"subscription",403:"access",429:"limit"}.get(exc.status,"unavailable")
            if exc.reason == "missing creditsBalance":
                status = "format"
            if exc.reason == "missing or invalid configuration":
                status = "configuration"
            if exc.reason == "cooldown":
                status = "limit"
            if status == "limit":
                ttl = 60
            value = dict(status=status)
        except Exception:
            value = dict(status="unavailable")
        _cached, _until = value, time.monotonic()+ttl
        return value


def probe():
    # Startup runs outside requests. Never log the token, balance, or account details.
    logger.warning("sigma_balance status=%s", snapshot()["status"])


def start_probe():
    if os.getenv("SIGMA_API_TOKEN") and not os.getenv("FIRESTORE_EMULATOR_HOST"):
        threading.Thread(target=probe, name="sigma-read", daemon=True).start()


def register(app, client):
    @app.get("/api/founder/sigma/balance")
    def sigma_balance():
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or len(header)>300:
            raise AuthError("Invalid session")
        authorize_drive_session(client, header[7:])
        response = jsonify(snapshot())
        response.headers["Cache-Control"] = "private, no-store"
        return response
