"""Opt-in internal scheduler for the always-on private panel."""
import logging
import os
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("America/Sao_Paulo")
_guard = threading.Lock()
_thread = None

def scheduler_enabled():
    from panel_registry import customer_service
    return (os.environ.get("IVEPLAY_INTERNAL_REMINDER_SCHEDULER") == "yes"
            and os.environ.get("IVEPLAY_SUBSCRIPTION_REMINDERS_ENABLED") == "yes"
            and (customer_service() or os.environ.get("IVEPLAY_PRIVATE_PANEL_PREVIEW") == "yes")
            and not os.environ.get("FIRESTORE_EMULATOR_HOST"))

def run_loop(stop):
    from run_subscription_reminders import main
    completed_day = None
    while not stop.is_set():
        now = datetime.now(ZONE)
        if scheduler_enabled() and now.hour >= 8 and completed_day != now.date():
            try:
                if main() is True:
                    completed_day = now.date()
            except Exception as exc:
                logging.getLogger(__name__).warning("internal_reminder_failed type=%s", type(exc).__name__)
        stop.wait(300)

def start_scheduler():
    global _thread
    if not scheduler_enabled():
        return False
    with _guard:
        if _thread is not None and _thread.is_alive():
            return False
        stop = threading.Event()
        _thread = threading.Thread(target=run_loop, args=(stop,), name="private-reminder-scheduler", daemon=True)
        _thread.start()
        return True
