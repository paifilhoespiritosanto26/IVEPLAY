"""Short-lived founder display data only. Never used for authorizing payments."""
import logging
import os
from threading import Lock, Thread
from time import monotonic
from founder_finance import founder_balance, report

_guard = Lock()
_current = {}
_log = logging.getLogger(__name__)


def _read(job, name, fn):
    try:
        value = fn(job["seller"])
        logging.getLogger("gunicorn.error").info("Wallet sync %s completed", name)
    except Exception as exc:
        cause = exc.__context__ or exc
        status = getattr(cause, "code", None)
        reason = {401:"access",403:"access",404:"not_found",429:"limited"}.get(status,"unavailable")
        if isinstance(cause, TimeoutError):
            reason = "timeout"
        value = {"error":reason}
        _log.warning("Wallet sync %s failed %s %s", name, reason, type(exc).__name__)
    with _guard:
        job[name] = value
        if "balance" in job and "statement" in job:
            job["finished"] = monotonic()


def snapshot(seller):
    # Only called after checking both the panel account and founder lock.
    if not seller or seller != os.getenv("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID"):
        raise ValueError("Founder required")
    global _current
    with _guard:
        now = monotonic()
        job = _current
        if (job.get("seller") != seller or
                ("finished" in job and now-job["finished"] >= 15) or
                now-job["started"] >= 60):
            job = _current = {"seller":seller, "started":now}
            for name, fn in (("balance",founder_balance),("statement",report)):
                Thread(target=_read,args=(job,name,fn),daemon=True).start()
        return {k:job.get(k) for k in ("balance","statement")}


def warm_on_render(client):
    # One read-only refresh on worker start, never on health checks.
    if os.getenv("RENDER_SERVICE_ID") != "srv-dcai0f5g1s2s73b6jcug":
        return
    def start():
        from founder_sale_inbox import binding, pinned
        try:
            ident = os.environ["IVEPLAY_INBOX_PANEL_FOUNDER_ID"]
            actor = client.collection("accounts").document(ident).get(timeout=3,retry=None).to_dict()
            seller = binding(ident,actor or {})
            if seller and pinned(client,ident):
                snapshot(seller)
            else:
                _log.warning("Wallet sync skipped: binding unavailable")
        except Exception as exc:
            _log.warning("Wallet sync skipped %s", type(exc).__name__)
    Thread(target=start,daemon=True).start()


def invalidate():
    global _current
    with _guard:
        _current = {}
