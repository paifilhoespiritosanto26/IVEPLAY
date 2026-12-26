"""Founder-only FSPLAY dashboard and explicit issuance. No provider responses in logs."""
import logging
import os
import threading
import time

from flask import jsonify, request
from drive_founder_access import authorize_drive_session
from firestore_auth import AuthError
from sigma_fsplay import balance, SigmaError, package_page, preview, calendar_month, package_hours

logger = logging.getLogger(__name__)
_lock = threading.Lock()
_cached = None
_until = 0
_trial_plans = None


def duration_available(hours):
    snapshot = _trial_plans
    # Never perform supplier I/O in a Firestore transaction.
    return snapshot is None or time.monotonic() >= snapshot[0] or hours in snapshot[1]


def confirm_duration(hours):
    """Refresh a stale catalog before showing an authenticated trial quote."""
    snapshot = _trial_plans
    if not os.getenv("FIRESTORE_EMULATOR_HOST") and (snapshot is None or time.monotonic() >= snapshot[0]):
        try:
            catalog()
        except SigmaError:
            return False
    return duration_available(hours)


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
    account = snapshot()
    status = account["status"]
    logger.warning("sigma_balance status=%s", status)
    if status != "connected":
        return
    try:
        rows = catalog()
        good = [v for row in rows if (v := offer(row))]
        for raw in rows:
            if raw.get("is_trial") == "YES" and raw.get("status") == "ACTIVE" and raw.get("is_adult") is False:
                duration = raw.get("duration")
                unit = str(raw.get("duration_in", "")).lower()
                keys = ("trial_hours", "min_trial_hours", "max_trial_hours", "allowed_trial_hours",
                        "trial_duration", "is_custom_trial", "is_active", "trial_limit",
                        "bouquets", "domains", "dns", "server_status")
                logger.warning("sigma_trial_plan duration=%s unit=%s options=%s",
                               duration if type(duration) is int and 0 <= duration <= 1440 else "other",
                               unit if unit in ("hours","hour","day","days","minutes","minute","months") else "other",
                               ",".join(field for field in keys if field in raw) or "none")
        logger.warning("sigma_monthly affordable=%s", any(
            x["kind"] == "calendar" and x["credits"] <= 1 and x["credits"] <= account.get("credits", -1)
            for x in good))
        logger.warning("sigma_automatic trial=%d monthly=%d",
                       sum(x["kind"]=="trial" and x["credits"]==0 for x in good),
                       sum(x["kind"]=="calendar" and x["credits"]<=1 for x in good))
        logger.warning("sigma_packages total=%d trial_ok=%d monthly_ok=%d month_units=%d",
                       len(rows), sum(x["kind"]=="trial" for x in good),
                       sum(x["kind"]=="calendar" for x in good),
                       sum(x.get("duration")==1 and str(x.get("duration_in")).lower()
                           in ("month","months") for x in rows))
    except SigmaError as exc:
        logger.warning("sigma_packages status=%s",error_code(exc))


def start_probe():
    if os.getenv("SIGMA_API_TOKEN") and not os.getenv("FIRESTORE_EMULATOR_HOST"):
        threading.Thread(target=probe, name="sigma-read", daemon=True).start()


def register(app, client):
    @app.get("/api/founder/sigma/balance")
    def sigma_balance():
        bearer(client)
        response = jsonify(snapshot())
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.post("/api/founder/sigma/issue")
    def sigma_issue():
        from sigma_issue import issue
        from streaming_center import payload
        owner = bearer(client)
        result = issue(client,request.headers["Authorization"][7:],owner,payload(),catalog,offer)
        response = jsonify(result)
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.get("/api/founder/sigma/packages")
    def sigma_packages():
        bearer(client)
        try:
            rows = catalog()
            result = dict(status="ok", items=[item for row in rows if (item := offer(row))])
        except SigmaError as exc:
            result = dict(status=error_code(exc))
        response = jsonify(result)
        response.headers["Cache-Control"] = "private, no-store"
        return response


def bearer(client):
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer ") or len(header)>300:
        raise AuthError("Invalid session")
    return authorize_drive_session(client, header[7:])


def error_code(exc):
    return {401:"token",402:"subscription",403:"access",429:"limit"}.get(
        exc.status, "limit" if exc.reason=="cooldown" else "unavailable")


def catalog():
    global _trial_plans
    rows = []
    for page in range(1, 11):
        time.sleep(.65)
        batch, last, _ = package_page(page)
        rows.extend(batch)
        if last == page:
            _trial_plans = (time.monotonic() + 300, frozenset(
                item["trial_hours"] for raw in rows if (item := offer(raw))
                and item["kind"] == "trial" and item["credits"] == 0))
            return rows
    raise SigmaError("incomplete catalog")


def offer(row):
    if row.get("is_adult") is not False or row.get("is_restreamer") not in (None,"NO"):
        return None
    trial = row.get("is_trial") == "YES"
    try:
        plan = preview(row, trial=trial)
    except ValueError:
        return None
    return dict(id=row["id"], server_id=row["server_id"], name=str(row.get("name") or row["id"])[:100],
                server=str(row.get("server") or row["server_id"])[:80],
                kind="trial" if trial else ("calendar" if calendar_month(row) else "monthly"), credits=plan.package_credits,
                **({"trial_hours":package_hours(row)} if trial else {}))
