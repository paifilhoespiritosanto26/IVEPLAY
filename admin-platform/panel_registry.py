"""Production panel registry, independent of the commercial payment ledger."""
import logging
import os
from google.cloud import firestore

SERVICE = "srv-dcai0f5g1s2s73b6jcug"
SOURCE = {"purpose":"iveplay-homologation", "project":"iveplay",
          "database":"(default)", "synthetic_data_only":True}
TARGET = {"purpose":"iveplay-panel-registry", "project":"iveplay",
          "database":"(default)", "synthetic_data_only":False,
          "payments":"separate", "version":1}
GUARD = "panel_registry_guard"
HISTORY = "panel_registry_cutover_v1"
LOG = logging.getLogger(__name__)


def customer_service():
    return os.getenv("RENDER_SERVICE_ID") == SERVICE


def environment():
    if (not customer_service() or any(k in os.environ for k in (
            "FIRESTORE_EMULATOR_HOST", "DATASTORE_EMULATOR_HOST"))
            or os.getenv("IVEPLAY_HOMOLOGATION_WRITE_TEST") != "no"
            or os.getenv("IVEPLAY_COMMERCIAL_MAC_ENABLED") != "yes"
            or os.getenv("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT") != "production"
            or not os.getenv("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT")
            or (os.getenv("IVEPLAY_COMMERCIAL_FIRESTORE_PROJECT") == "iveplay"
                and os.getenv("IVEPLAY_COMMERCIAL_FIRESTORE_DATABASE") == "(default)")):
        raise RuntimeError("Registry environment refused")
    return "iveplay", "(default)"


def check(db, tx=None, *, transition=True):
    if (db.project != "iveplay" or getattr(db, "_database_string", None)
            != "projects/iveplay/databases/(default)"):
        raise RuntimeError("Registry database mismatch")
    system = db.collection("system")
    def fetch(key):
        return system.document(key).get(transaction=tx, timeout=8, retry=None)
    current, old = fetch(GUARD), fetch("homologation_guard")
    if fetch("commercial_guard").exists:
        raise RuntimeError("Payment database cannot be used as registry")
    if current.exists:
        value = current.to_dict()
        if (value != TARGET or value.get("synthetic_data_only") is not False
                or type(value.get("version")) is not int or old.exists):
            raise RuntimeError("Registry guard invalid")
        return "production"
    if (transition and old.to_dict() == SOURCE
            and old.to_dict().get("synthetic_data_only") is True
            and not fetch(HISTORY).exists):
        return "transition"
    raise RuntimeError("No valid registry marker")


def transition_guard(db):
    """Move only the database guard. Keep a recoverable copy and untouched business records."""
    environment()
    system = db.collection("system")

    @firestore.transactional
    def move(tx):
        if check(db, tx) == "production":
            return "already_protected"
        root = system.document("super_admin").get(transaction=tx).to_dict() or {}
        uid = root.get("account_id")
        if not isinstance(uid, str) or not uid or "/" in uid or set(root) != {"account_id"}:
            raise RuntimeError("Registry owner unavailable")
        actor = db.collection("accounts").document(uid).get(transaction=tx).to_dict() or {}
        if actor.get("status") != "active" or actor.get("role") != "super_admin":
            raise RuntimeError("Registry owner inactive")
        control = system.document("private_pilot_budget_v1").get(transaction=tx).to_dict() or {}
        if control.get("enabled") is not True:
            raise RuntimeError("Device admissions disabled")
        tx.create(system.document(HISTORY), {"before":SOURCE, "after":TARGET,
                  "at":firestore.SERVER_TIMESTAMP})
        tx.create(system.document(GUARD), TARGET)
        tx.delete(system.document("homologation_guard"))
        return "protected"

    result = move(db.transaction(max_attempts=3))
    check(db, transition=False)
    db._ive_registry_phase = "production"
    LOG.warning("registry_cutover result=%s payments=isolated", result)


def excluded(path):
    return path.startswith(("/api/founder/asaas/", "/api/asaas/",
                            "/api/panel-sale/", "/panel-sale/", "/api/activation-checkout/",
                            "/activation-preview/", "/activation-visual/")) or path in {
        "/api/panel-invites", "/api/founder/setup", "/api/founder/drive/pilot-test",
        "/api/founder/notifications/test", "/api/founder/foguetinho/test",
        "/activation-checkout.js",
    }


def protect(app):
    """Nothing in the demonstration and test checkout surfaces is publicly mounted."""
    from flask import Response
    previous = app.wsgi_app

    def dispatch(environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path in {"/activation-preview", "/activation-visual", "/activation-checkout"}:
            if environ.get("REQUEST_METHOD") in ("GET", "HEAD"):
                # Drop legacy query strings and fragments, never reinterpret a sandbox ticket.
                return Response(status=302, headers={"Location":"/commercial-activation#",
                        "Cache-Control":"no-store","Referrer-Policy":"no-referrer"})(environ,start_response)
            return Response(status=404)(environ,start_response)
        if excluded(path):
            return Response('{"error":"Not found"}', status=404, mimetype="application/json",
                            headers={"Cache-Control":"no-store"})(environ,start_response)
        return previous(environ,start_response)

    app.wsgi_app = dispatch
