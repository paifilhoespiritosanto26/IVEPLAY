"""Linux only. Isolated operator must be listening on the same instance.
No network port, file payload, credentials in logs or admission from HTTP.
"""
import os
import select
import stat
import time
from contextlib import contextmanager
import premium_index_check as p


def _directory():
    return "/tmp/iveplay-premium-" + str(os.geteuid())


def _safe(path, kind, mode):
    info = os.lstat(path)
    return (info.st_uid == os.geteuid() and kind(info.st_mode)
            and stat.S_IMODE(info.st_mode) == mode)


def forward(ident, key):
    """Best effort only. The operator validates the index before acting."""
    env = os.environ
    if (env.get("IVEPLAY_PREMIUM_LOCAL_PROOF_ENABLED") != "yes"
            or env.get("FIRESTORE_EMULATOR_HOST")
            or env.get("IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED") == "yes"
            or env.get("IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED") == "yes"
            or ident != env.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
            or not p._matches(ident, r"[a-f0-9]{32}")
            or not p._matches(key, r"[a-f0-9]{64}")):
        return False
    directory = _directory()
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
def _listen():
    directory = _directory()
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
    wait = min(120, until - int(time.time()))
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


def run(private, commercial, *, customer_id, expected_tax_id, historical_review_approved=False):
    from premium_commercial_admission import _scope, _admit_verified_index
    ident = os.environ.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
    if historical_review_approved is not True:
        raise p.RecoveryError("Operator review required")
    scope = _scope(ident)
    with _listen() as listener:
        fingerprint = _receive(listener, ident, int(scope[2]))
    if _scope(ident) != scope:
        raise p.RecoveryError("Operator scope changed")
    return _admit_verified_index(private, commercial, ident, fingerprint,
            customer_id=customer_id, expected_tax_id=expected_tax_id,
            historical_review_approved=historical_review_approved)


def main():
    import getpass
    import sys
    import warnings
    from contextlib import ExitStack
    from google.cloud import firestore
    from google.oauth2 import service_account
    from mac_commercial_client import create_commercial_client
    from premium_commercial_admission import _scope
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise p.RecoveryError("Interactive operator console required")
    ident = os.environ.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")
    mac, seller, until = _scope(ident)
    print("PREMIUM", mac, "Fundador", seller, "Sem liberar licença ou emitir PIX.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        customer = getpass.getpass("Cliente Asaas autorizado: ")
        tax = getpass.getpass("CPF/CNPJ autorizado: ")
    if input("Após revisar bloqueios históricos e vendedor, digite VINCULAR PREMIUM: ") != "VINCULAR PREMIUM":
        return
    credentials = service_account.Credentials.from_service_account_file(
        "/etc/secrets/firebase-service-account.json")
    if (credentials.project_id != "iveplay"
            or credentials.service_account_email != "iveplay-render@iveplay.iam.gserviceaccount.com"):
        raise p.RecoveryError("Unexpected source")
    with ExitStack() as stack:
        private = firestore.Client(project="iveplay", database="(default)", credentials=credentials)
        stack.callback(private.close)
        commercial = create_commercial_client()
        stack.callback(commercial.close)
        if _scope(ident) != (mac, seller, until):
            raise p.RecoveryError("Operator scope changed")
        print("Atualize a licença no PREMIUM em até 120 segundos, antes do fim da janela.")
        result = run(private, commercial, customer_id=customer, expected_tax_id=tax,
                     historical_review_approved=True)
        print(result["status"], "Consulte a licença novamente no PREMIUM.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print("Operação interrompida ou resultado incerto. Verifique o cadastro antes de repetir.",
              type(exc).__name__)
        raise SystemExit(1) from None
