"""Availability snapshots. Never look up a customer, start a trial or initiate a payment."""
import logging
import os
import threading
import time

from flask import jsonify
from google.cloud import firestore

from firestore_contention import retry_conflict

INTERVAL = 120
GAP = 360
WINDOW = 10
REASONS = {"limited", "paused", "licenses", "portal", "responses", "catalog", "storage"}
STATES = {"ok", "checking", "incident", "recovering"}
log = logging.getLogger(__name__)


def sample(app, client):
    limits, recent = app.extensions.get("rescue_device", (None, None))
    if not limits or app.extensions.get("iveplay_catalog_client") is not client:
        return "catalog"
    try:
        capacity, _ = limits.status_capacity()
        if capacity != "available":
            return capacity if capacity in ("paused", "limited") else "licenses"
        checkout = app.extensions.get("iveplay_commercial_checkout")
        worker = app.extensions.get("iveplay_commercial_scheduler")
        if not checkout or not worker or not worker.ready() or not checkout.extensions.get("iveplay_catalog_status"):
            return "portal"
        # Verify access to the commercial store without reading a customer's fields.
        guard = worker.client.collection("system").document("commercial_guard").get(
            timeout=4, retry=None).to_dict() or {}
        if guard.get("purpose") != "iveplay-commercial" or guard.get("synthetic_data_only") is not False:
            return "licenses"
        last = recent.snapshot() if recent else None
        if last and last["seconds_ago"] < INTERVAL:
            if last["code"] == 429:
                return "limited"
            if last["code"] >= 500:
                return "responses"
        return None
    except Exception:
        return "licenses"


def transition(previous, issue, now):
    """Single incident at a time. Overlapping workers cannot confirm each other."""
    old = previous or {}
    last = old.get("checked_at", 0)
    if last and now - last < INTERVAL - 3:
        return old
    events = list(old.get("events", []))[:WINDOW]
    state = old.get("state", "ok")
    since = old.get("since", now)
    reason = old.get("reason")
    if last and now - last > GAP:
        events.insert(0, dict(kind="gap", start=last, at=now))
        state = "incident" if state in ("incident","recovering") else "ok"
    if issue:
        if state == "ok":
            state, since, reason = "checking", now, issue
        elif state == "checking":
            state, reason = "incident", issue
            events.insert(0, dict(kind="incident", reason=issue, start=since, at=now))
        else:
            state, reason = "incident", issue
    elif state == "incident":
        state = "recovering"
    else:
        if state == "recovering":
            events.insert(0, dict(kind="recovery", reason=reason, start=since, at=now))
        if state != "ok":
            since = now
        state, reason = "ok", None
    return dict(checked_at=now, state=state, since=since, reason=reason, events=events[:WINDOW])


def snapshot(row, now, private=False):
    # Both outputs are allowlisted. Never forward database fields or exception text.
    at = row.get("checked_at")
    if type(at) is not int or at <= 0:
        return dict(state="starting", checked_at=0)
    state = row.get("state")
    if state not in STATES or not 0 <= now - at <= GAP:
        state = "stale"
    reason = row.get("reason")
    reason = reason if reason in REASONS else None
    group = ("portal" if reason=="portal" else "monitor" if reason=="storage"
             else "licenses" if reason else None)
    since = row.get("since")
    result = dict(state=state, service=group, checked_at=at,
                  since=since if type(since) is int else at)
    events = []
    for item in row.get("events", [])[:WINDOW]:
        if (not isinstance(item,dict) or item.get("kind") not in ("incident","recovery","gap")
                or type(item.get("at")) is not int or type(item.get("start")) is not int):
            continue
        events.append(dict(kind=item["kind"], at=item["at"], start=item["start"],
                           reason=item.get("reason") if item.get("reason") in REASONS else None))
    if private:
        result.update(reason=reason, events=events)
    else:
        # Let the external observer distinguish an intervening recovery from a repeat.
        result["recovered_at"] = next((i["at"] for i in events if i["kind"]=="recovery"),0)
    return result


def save(client, issue, now):
    doc = client.collection("panel_service_health").document("current_v1")

    @firestore.transactional
    def update(tx):
        old = doc.get(transaction=tx, timeout=4, retry=None).to_dict() or {}
        row = transition(old, issue, now)
        if row != old:
            tx.set(doc, row)
        return row
    return retry_conflict(lambda: update(client.transaction(max_attempts=2)))


class Monitor:
    def __init__(self, app, client):
        self.app, self.client = app, client
        self.lock = threading.Lock()
        self.data = {}
        self.thread = None
        self.pid = os.getpid()

    def tick(self):
        issue = sample(self.app, self.client)
        now = int(time.time())
        try:
            row = save(self.client, issue, now)
        except Exception:
            # Keep a short-lived local alarm even if the history store is unreachable.
            row = transition(self.data, "storage", now)
            log.warning("panel_monitor history_unavailable")
        if self.data.get("state") != row["state"]:
            log.warning("panel_monitor state=%s", row["state"])
        self.data = row

    def loop(self):
        while os.getpid() == self.pid:
            start = time.monotonic()
            try:
                self.tick()
            except Exception:
                log.warning("panel_monitor check_failed")
            time.sleep(max(10, INTERVAL - (time.monotonic() - start)))

    def start(self):
        # First request after the commercial runtime has been mounted in this PID.
        if self.pid != os.getpid():
            self.__init__(self.app, self.client)
        if self.thread and self.thread.is_alive():
            return
        with self.lock:
            if not self.thread or not self.thread.is_alive():
                self.thread = threading.Thread(target=self.loop, name="panel-monitor", daemon=True)
                self.thread.start()

    def report(self, private=False):
        return snapshot(self.data, int(time.time()), private)


def install(app, client):
    monitor = Monitor(app, client)
    app.extensions["panel_monitor"] = monitor

    @app.before_request
    def monitor_start():
        try:
            monitor.start()
        except Exception:
            log.warning("panel_monitor start_failed")

    @app.get("/health/monitor")
    def summary():
        response = jsonify(monitor.report())
        response.headers["Cache-Control"]="no-store"
        return response
