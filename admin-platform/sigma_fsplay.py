"""FSPLAY Sigma v1. Fixed endpoints, no redirects or automatic retries."""
import http.client
import json
import math
import os
import re
import secrets
import time
from dataclasses import dataclass
from threading import Lock

_HOST = "fsplayy.top"
_BASE = "/api/reseller-api/v1"
_gate = Lock()
_next = 0.0


class SigmaError(Exception):
    def __init__(self, reason, status=None, headers=None, *, field=None):
        super().__init__(reason)
        self.reason = reason
        self.status = status
        self.headers = headers or {}
        self.field = field if field in _CREATE_FIELDS else None


_CREATE_FIELDS = ("package_id", "server_id", "connections", "trial_hours")


def _validation_field(response):
    """Extract only a known input field. Never keep provider messages or values."""
    try:
        raw = response.read(65537)
        if len(raw) <= 65536:
            errors = json.loads(raw).get("errors")
            if isinstance(errors, dict):
                return next((field for field in _CREATE_FIELDS if field in errors), None)
    except (AttributeError, OSError, http.client.HTTPException, ValueError, RecursionError):
        pass
    return None


class CustomerRecord(dict):
    """Transport status belongs to the HTTP response, never to a field in the JSON."""
    def __init__(self, fields, status):
        super().__init__(fields)
        self.http_status = status


def customer_data(data):
    """Accept a direct record or one nested customer with its own playlist."""
    if not isinstance(data, dict):
        raise ValueError("invalid customer")
    if "customer" not in data:
        return data
    inner = data["customer"]
    if not isinstance(inner, dict):
        raise ValueError("invalid customer")
    row = inner.copy()
    # Never splice an identity, server, subscription or credential from another row.
    for key in ("id", "server_id", "package_id", "connections", "status", "is_trial",
                "expires_at", "is_mag", "package_is_adult", "username", "password"):
        if key in data and (type(data[key]) is not type(inner.get(key)) or data[key] != inner.get(key)):
            raise ValueError("conflicting customer")
    for key in ("m3u_url", "playlist"):
        link = data.get(key)
        if link is not None:
            if any(row.get(k) not in (None, link) for k in ("m3u_url", "playlist")):
                raise ValueError("conflicting playlist")
            row[key] = link
    return row


def _get(path):

    if not re.fullmatch(r"/me|/packages\?page=[1-9][0-9]?&per_page=100", path):
        raise ValueError("unsupported diagnostic")
    return _send(path)


def create_customer(package, trial):
    plan = preview(package, trial=trial)
    obj, meta = _send("/customers", plan.body)
    status = meta.get("http_status")
    try:
        if obj.get("errors") or obj.get("error") or obj.get("success") is False:
            raise ValueError("ambiguous response")
        return CustomerRecord(customer_data(obj.get("data")), status)
    except ValueError:
        raise SigmaError("invalid customer", status) from None


def _send(path, payload=None):
    global _next

    if payload is not None and path != "/customers":
        raise ValueError("unsupported mutation")
    token = os.environ.get("SIGMA_API_TOKEN", "")
    if not re.fullmatch(r"[!-~]{1,4096}", token):
        raise SigmaError("missing or invalid configuration")
    with _gate:
        delay = _next - time.monotonic()
        if delay > .61:
            raise SigmaError("cooldown", 429)
        if delay > 0:
            # Normal spacing between catalog, wallet and create requests is not a refusal.
            time.sleep(delay + .01)
        _next = time.monotonic() + .6
        conn = http.client.HTTPSConnection(_HOST, timeout=8)
        try:
            headers = {
                "Authorization": "Bearer " + token, "Accept": "application/json"}
            if payload is None:
                conn.request("GET", _BASE + path, headers=headers)
            else:
                headers["Content-Type"] = "application/json"
                conn.request("POST", _BASE + path, headers=headers, body=json.dumps(payload))
            res = conn.getresponse()
            headers = {k.lower(): v for k, v in res.getheaders()
                       if k.lower() in {"retry-after", "x-ratelimit-limit",
                                        "x-ratelimit-remaining", "x-ratelimit-reset"}}
            if res.status == 429 or headers.get("x-ratelimit-remaining") == "0":
                wait = headers.get("retry-after", "")
                delay = int(wait) if re.fullmatch("[0-9]{1,10}", wait) else 60 + secrets.randbelow(10)
                _next = time.monotonic() + max(1, delay)
            if res.status not in ((200,) if payload is None else (200,201)):
                field = _validation_field(res) if payload is not None and res.status == 422 else None
                raise SigmaError("request refused", res.status, headers, field=field)
            body = res.read(1048577)
            if len(body) > 1048576:
                raise SigmaError("oversize response", res.status, headers)
            try:
                obj = json.loads(body)
            except (ValueError, RecursionError):
                raise SigmaError("invalid response", res.status, headers) from None
            if not isinstance(obj, dict):
                raise SigmaError("invalid response", res.status, headers)
            if payload is not None:
                headers["http_status"] = res.status
            return obj, headers
        except (OSError, http.client.HTTPException, ValueError):
            raise SigmaError("transport or decoding failure") from None
        finally:
            conn.close()


def balance():
    obj, headers = _get("/me")
    row = obj.get("data")
    if not isinstance(row, dict) or type(row.get("creditsBalance")) is not int:
        raise SigmaError("missing creditsBalance")
    return row["creditsBalance"], headers


def package_page(page=1):
    if type(page) is not int or not 1 <= page <= 99:
        raise ValueError("invalid page")
    obj, headers = _get(f"/packages?page={page}&per_page=100")
    rows, meta = obj.get("data"), obj.get("meta")
    if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
        raise SigmaError("invalid packages")
    if not isinstance(meta, dict) or meta.get("current_page") != page or type(meta.get("last_page")) is not int:
        raise SigmaError("invalid pagination")
    return rows, meta["last_page"], headers


@dataclass(frozen=True)
class Preview:
    path: str
    body: dict
    package_credits: float
    requires_payment: bool


def _ident(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise ValueError("invalid identifier")
    return value


def calendar_month(package):
    return (package.get("duration")==1 and
            str(package.get("duration_in")).strip().lower() in ("month","months"))


def preview(package, *, trial, customer=None):
    """One connection. Inputs must come from the same seller's verified records.
    No payment, credit deduction, account creation or renewal is performed.
    """
    if type(trial) is not bool or package.get("status") != "ACTIVE":
        raise ValueError("inactive or unknown package")
    server, plan = _ident(package.get("server_id")), _ident(package.get("id"))
    if package.get("is_trial") != ("YES" if trial else "NO"):
        raise ValueError("wrong package type")
    cost = package.get("credits")
    if type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0:
        raise ValueError("unknown cost")
    if package.get("is_mag") != "NO" or package.get("connections") != 1:
        raise ValueError("expected a single non-MAG connection")
    path = "/customers"
    body = dict(package_id=plan, connections=1)
    if trial:
        if customer is not None or cost != 0:
            raise ValueError("only new zero-credit trials")
        body["trial_hours"] = 4
    elif not calendar_month(package) and (package.get("duration") != 30 or
            str(package.get("duration_in")).lower() not in ("day","days")):
        raise ValueError("expected 30 days or one month")
    if customer is None:
        body["server_id"] = server
    else:
        if customer.get("server_id") != server or customer.get("connections") != 1:
            raise ValueError("customer mismatch")
        path = "/customers/" + _ident(customer.get("id")) + "/renew"
    return Preview(path, body, cost, not trial)
