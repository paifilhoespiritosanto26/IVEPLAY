"""Opt-in commercial processing on the single-worker panel; no charge creation."""
import logging
import os
import threading
import time
from flask import Response
from mac_commercial_client import create_commercial_client
from mac_commercial_hosting import attach_commercial_webhook, WEBHOOK_PATH
from mac_commercial_worker import process_commercial_inbox

logger = logging.getLogger(__name__)
INTERVAL = 60
MAX_STALE = 180
REQUIRED = (
    "IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED",
    "IVEPLAY_COMMERCIAL_MAC_ENABLED",
    "IVEPLAY_COMMERCIAL_WORKER_ENABLED",
    "IVEPLAY_COMMERCIAL_RECONCILIATION_ENABLED",
    "IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED",
    "IVEPLAY_COMMERCIAL_WEBHOOK_MOUNT_ENABLED",
    "IVEPLAY_COMMERCIAL_WEBHOOK_ENABLED",
    "IVEPLAY_COMMERCIAL_WORKER_READY",
)

def enabled():
    return not os.environ.get("FIRESTORE_EMULATOR_HOST") and all(
        os.environ.get(k) == "yes" for k in REQUIRED)

class CommercialInboxScheduler:
    def __init__(self, client, *, clock=time.monotonic, process=process_commercial_inbox):
        self.client = client
        self.clock = clock
        self.process = process
        self.stop = threading.Event()
        self.cursors = {}
        self.last_success = None
        self.thread = None

    def ready(self):
        last = self.last_success
        return (enabled() and self.thread is not None and self.thread.is_alive()
                and not self.stop.is_set() and last is not None
                and 0 <= self.clock() - last <= MAX_STALE)

    def tick(self):
        if not enabled():
            self.last_success = None
            return False
        try:
            result = self.process(self.client, cursors=self.cursors, limit=10)
            if result.get("status") != "processed":
                self.last_success = None
                return False
            self.cursors = result["cursors"]
            self.last_success = self.clock()
            return True
        except Exception as exc:
            self.last_success = None
            logger.warning("Commercial scheduler pass failed (%s)", type(exc).__name__)
            return False

    def run(self):
        try:
            while not self.stop.is_set():
                self.tick()
                self.stop.wait(INTERVAL)
        finally:
            self.last_success = None
            self.client.close()

    def start(self):
        self.thread = threading.Thread(target=self.run, name="commercial-mac-inbox", daemon=True)
        self.thread.start()

def attach_commercial_runtime(app):
    if not enabled() or "iveplay_commercial_scheduler" in app.extensions:
        return False
    client = create_commercial_client()
    worker = CommercialInboxScheduler(client)
    original = app.wsgi_app
    try:
        if not attach_commercial_webhook(app):
            client.close()
            return False
        previous = app.wsgi_app
        def dispatch(environ, start_response):
            if (environ.get("REQUEST_METHOD") == "POST"
                    and environ.get("PATH_INFO") == WEBHOOK_PATH
                    and not worker.ready()):
                return Response('{"status":"retry"}', status=503,
                    mimetype="application/json", headers={"Cache-Control":"no-store"})(environ, start_response)
            return previous(environ, start_response)
        app.wsgi_app = dispatch
        app.extensions["iveplay_commercial_scheduler"] = worker
        worker.start()
        return True
    except Exception:
        app.wsgi_app = original
        app.extensions.pop("iveplay_commercial_scheduler", None)
        webhook_client = app.extensions.pop("iveplay_commercial_webhook_client", None)
        worker.stop.set()
        if worker.thread is None or not worker.thread.is_alive():
            client.close()
        if webhook_client is not None:
            webhook_client.close()
        raise
