"""Linux only. Isolated operator must be listening on the same instance.
No network port, file payload, credentials in logs or admission from HTTP.
"""
import os
import select
import stat
import time
from contextlib import contextmanager
import premium_index_check as p


def _directory(ident):
    if not p._matches(ident, r"[a-f0-9]{32}"):
        raise p.RecoveryError("Invalid installation")
    return "/tmp/iveplay-ultra-" + str(os.geteuid()) + "-" + p._digest(ident)


def _safe(path, kind, mode):
    info = os.lstat(path)
    return (info.st_uid == os.geteuid() and kind(info.st_mode)
            and stat.S_IMODE(info.st_mode) == mode)


def forward(ident, key):
    """Best effort only. The operator validates the index before acting."""
    if (os.environ.get("FIRESTORE_EMULATOR_HOST")
            or not p._matches(ident, r"[a-f0-9]{32}")
            or not p._matches(key, r"[a-f0-9]{64}")):
        return False
    directory = _directory(ident)
    path = directory + "/proof"
    try:
        if not _safe(directory, stat.S_ISDIR, 0o700) or not _safe(path, stat.S_ISFIFO, 0o600):
            return False
        fd = os.open(path, os.O_WRONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        try:
            if not stat.S_ISFIFO(os.fstat(fd).st_mode):
                return False
            return os.write(fd, (ident + p._digest(key)).encode("ascii")) == 96
        finally:
            os.close(fd)
    except OSError:
        return False


@contextmanager
def _listen(ident):
    directory = _directory(ident)
    path = directory + "/proof"
    os.mkdir(directory, 0o700)
    try:
        # Render may inherit setgid (02700). Normalize only our newly created directory.
        os.chmod(directory, 0o700)
        if not _safe(directory, stat.S_ISDIR, 0o700):
            raise p.RecoveryError("Unsafe local directory")
        os.mkfifo(path, 0o600)
        try:
            fd = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW)
            try:
                yield fd
            finally:
                os.close(fd)
        finally:
            os.unlink(path)
    finally:
        os.rmdir(directory)


def _receive(listener, ident, until):
    wait = min(300, until - int(time.time()))
    if wait <= 0:
        raise p.RecoveryError("Expired operator session")
    if not select.select([listener], [], [], wait)[0]:
        raise p.RecoveryError("No device proof")
    payload = os.read(listener, 97)
    if (len(payload) != 96 or payload[:32] != ident.encode("ascii")
            or int(time.time()) >= until):
        raise p.RecoveryError("Unexpected proof")
    fingerprint = payload[32:].decode("ascii")
    if not p._matches(fingerprint, r"[a-f0-9]{64}"):
        raise p.RecoveryError("Invalid proof")
    return fingerprint


def inspect_trial(db, tx, ident, mac, fingerprint=None):
    import premium_history_audit as history
    if not p._matches(mac, r"02(?::[0-9A-F]{2}){5}"):
        raise p.RecoveryError("Invalid MAC")
    if fingerprint is not None:
        if (not p._matches(fingerprint, r"[a-f0-9]{64}")
                or p._row(db, tx, "device_keys", p._digest("ultra_hd:" + fingerprint)) != {"id": ident}):
            raise p.RecoveryError("Device proof refused")
    report = history._inspect(db, tx, ident, mac, app="ultra_hd")
    if (report["pilot_trial"] != "prior_three_day_trial"
            or not report["unchanged"] or not report["same_creation_time"]
            or report["seller_history"] != "no_attribution_event_found"
            or any(report[k] for k in (
                "client_contacts", "device_claim_codes", "activation_portal_pending",
                "activation_order_pending", "private_premium_recovery_anchors",
                "activation_portal_tickets", "activation_checkout_orders",
                "private_asaas_mac_orders", "persistent_trial_index", "audit_events",
                "temporary_recovery_reference", "checkout_session", "private_receipt"))
            or p._references(db, tx, "audit_events", "actor_id", ident)
            or p._references(db, tx, "verified_list_bindings", "id", ident)):
        raise p.RecoveryError("Historical review required")
    pilot = p._ref(db, "system", "clean_install_ultra_hd_trial_v1").get(transaction=tx)
    data = pilot.to_dict()
    start, end = data["started_at"], data["expires_at"]
    hints = p._references(db, tx, "registration_hint_index", "trial_started_at", start)
    if (set(data) != {"started_at", "expires_at", "installation_id"}
            or end > int(time.time()) or len(hints) != 1
            or not p._matches(hints[0].id, r"[a-f0-9]{64}")
            or hints[0].to_dict() != dict(app="ultra_hd", trial_started_at=start,
                                         trial_expires_at=end)
            or any(d.create_time is None or d.create_time != d.update_time
                   or d.create_time.isoformat() != report["created_at"]
                   for d in (pilot, hints[0]))):
        raise p.RecoveryError("Inconsistent trial history")
    return start, end


def verify(private, mac):
    from google.cloud import firestore
    index = p._ref(private, "device_macs", p._digest("ultra_hd:" + mac)).get().to_dict()
    ident = (index or {}).get("id")
    _directory(ident)
    read = firestore.transactional(inspect_trial_tx)
    before = read(private.transaction(read_only=True), private, ident, mac, None)
    with _listen(ident) as listener:
        print("ULTRA HD: toque em Consultar ativação em até 5 minutos.", flush=True)
        proof = _receive(listener, ident, int(time.time()) + 300)
    if before != read(private.transaction(read_only=True), private, ident, mac, proof):
        raise p.RecoveryError("Trial changed")
    return ident, proof


def inspect_trial_tx(tx, private, ident, mac, proof):
    return inspect_trial(private, tx, ident, mac, proof)
