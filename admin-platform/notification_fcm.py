"""Private FCM delivery helper; no public endpoint or automatic financial actions."""
import hashlib
import os
import re
import time
from google.cloud import firestore
import firestore_auth as auth

CATEGORIES = frozenset(("pix", "sales", "customers", "renewals", "withdrawals", "activations", "messages", "credits"))

NOTICE_TEXT = {
    "license_pix": ("Pix recebido • Licença ativada", "Pagamento confirmado. Consulte a licença no painel."),
    "license_paid": ("Licença ativada", "Pagamento confirmado. Consulte a licença no painel."),
    "player_registered": ("Novo aparelho", "Um novo aparelho iniciou o teste do aplicativo."),
    "stream_trial_ready": ("Teste de canais liberado", "A lista de teste foi entregue ao aplicativo."),
    "stream_paid": ("Pagamento de streaming confirmado", "Lista mensal em preparação. Consulte o pedido no painel."),
    "stream_month_ready": ("Assinatura de canais liberada", "A lista mensal foi entregue ao aplicativo."),
    "stream_review": ("Verificar pedido de streaming", "Abra Streaming e confira os pedidos pendentes."),
    "stream_request": ("Pedido de streaming", "Abra a central para atender o pedido."),
    "messages": ("Nova mensagem", "Você recebeu uma mensagem. Abra seu painel para conversar."),
    "pix": ("PIX recebido", "Você recebeu um PIX. Consulte seu painel."),
    "sales": ("Nova venda", "Você tem uma nova venda. Consulte seu painel."),
    "customers": ("Novo cliente", "Um novo cliente foi cadastrado."),
    "renewals": ("Aviso de renovação", "Consulte as renovações no seu painel."),
    "expiry_manual": ("Aviso de vencimento", "Confira a data de vencimento da sua assinatura no painel."),
    "expiry_0": ("Aviso de vencimento", "Sua assinatura vence hoje."),
    "expiry_1": ("Aviso de vencimento", "Sua assinatura vence amanhã."),
    "expiry_3": ("Aviso de vencimento", "Sua assinatura vence em 3 dias."),
    "expiry_7": ("Aviso de vencimento", "Sua assinatura vence em 7 dias."),
    "subscription_renewed": ("Assinatura renovada", "Sua assinatura mensal foi renovada. Consulte a validade no painel."),
    "withdrawals": ("Saque realizado", "Consulte o saque no seu painel."),
    "credits": ("Créditos recebidos", "Você recebeu novos créditos. Consulte seu saldo."),
    "activations": ("Ativação de MAC", "Uma nova ativação foi realizada."),
    "sandbox_payment": ("Pagamento de teste confirmado", "Asaas Sandbox: pagamento simulado confirmado. Nenhum valor real recebido."),
    "test": ("Teste de notificação", "O recebimento remoto do IVEPLAY está funcionando."),
}


_CATEGORY_KINDS = {
    "customers": ("player_registered",),
    "sales": ("license_pix", "license_paid", "sandbox_payment", "test", "stream_request", "stream_paid", "stream_trial_ready", "stream_month_ready", "stream_review"),
    "renewals": ("subscription_renewed", "expiry_manual", "expiry_7", "expiry_3", "expiry_1", "expiry_0"),
}


def web_settings():
    """Client configuration for the authorized panel. Never expose server credentials."""
    import json
    config = {}
    vapid = os.environ.get("IVEPLAY_FCM_VAPID_PUBLIC_KEY", "")
    try:
        raw = json.loads(os.environ.get("IVEPLAY_FCM_WEB_CONFIG", "{}"))
        keys = ("apiKey", "appId", "projectId", "messagingSenderId")
        if isinstance(raw, dict):
            config = {k: raw.get(k) for k in keys}
    except (ValueError, TypeError):
        pass
    ready = (os.environ.get("IVEPLAY_NOTIFICATION_DEVICE_REGISTRY") == "yes"
             and config.get("projectId") == "iveplay"
             and all(isinstance(v, str) and 1 <= len(v) <= 256 for v in config.values())
             and len(config) == 4
             and re.fullmatch(r"[A-Za-z0-9_-]{87}", vapid) is not None)
    return {"ready":True,"config":config,"vapidKey":vapid} if ready else {"ready":False}


def _validate_recipient(account_id, category):
    if not isinstance(account_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", account_id) or category not in CATEGORIES:
        raise ValueError("Invalid notification recipient or category")


def send_notice(client, account_id, category, *, notice_kind=None, details=None):
    """Keep web push generic. Only the paired founder feed accepts details."""
    notice_kind = category if notice_kind is None else notice_kind
    if notice_kind not in NOTICE_TEXT or (notice_kind != category and notice_kind not in _CATEGORY_KINDS.get(category, ())):
        raise ValueError("Invalid notification kind")
    native_target = None
    if os.environ.get("IVEPLAY_NOTIFICATION_DEVICE_REGISTRY") == "yes":
        _validate_recipient(account_id, category)
        try:
            from founder_android import publish
            native_target = publish(client, account_id, notice_kind, details)
        except Exception as exc:
            import logging
            logging.warning("native_notice_unavailable type=%s", type(exc).__name__)
    if os.environ.get("IVEPLAY_NOTIFICATION_FCM_SEND") != "yes":
        return {"sent": 0, "enabled": False}
    _validate_recipient(account_id, category)
    app = notification_app()
    if native_target:
        wake_phone(native_target, app)
    return _deliver_registered_notice(client, account_id, category, notice_kind, app)



def notification_app():
    import firebase_admin
    from firebase_admin import credentials
    try:
        app = firebase_admin.get_app("iveplay-notifications")
    except ValueError:
        cred = credentials.Certificate("/etc/secrets/firebase-service-account.json")
        if cred.project_id != "iveplay":
            raise RuntimeError("Unexpected FCM project")
        try:
            app = firebase_admin.initialize_app(cred, {"projectId": "iveplay"}, name="iveplay-notifications")
        except ValueError:
            app = firebase_admin.get_app("iveplay-notifications")
    if app.project_id != "iveplay":
        raise RuntimeError("Unexpected FCM project")
    return app


def wake_phone(token, app=None):
    """No notification payload: the authenticated inbox owns content and deduplication."""
    if not token or os.getenv("IVEPLAY_NOTIFICATION_FCM_SEND") != "yes":
        return
    try:
        from firebase_admin import messaging
        messaging.send(messaging.Message(token=token, data={"kind":"founder_sync_v1"},
            android=messaging.AndroidConfig(priority="high", ttl=300, collapse_key="founder_sync",
                restricted_package_name="com.iveplay.fundador.alertas")),app=app or notification_app())
    except Exception as exc:
        import logging
        logging.warning("founder_sync unavailable=%s",type(exc).__name__)


def _registrations(client, account_id, category, *, info=False):
    """Recheck device permissions in a transaction before returning a token or status."""
    # A paid license is one event even if the owner selected several topics.
    topics = category if isinstance(category, tuple) else (category,)
    collection = client.collection("private_notification_devices")
    devices = collection.where(filter=firestore.FieldFilter("account_id", "==", account_id))
    # Filtering both account and expiry on the server requires a composite index.
    # Project only the lease so stale entries never displace current devices.
    @firestore.transactional
    def verify(tx, candidate):
        now = int(time.time())
        row = candidate.reference.get(transaction=tx).to_dict() or {}
        if row.get("account_id") != account_id or row.get("expires_at", 0) <= now:
            return None, "device_expired_or_changed"
        key, token = row.get("session_key"), row.get("token")
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
            return None, "invalid_session_reference"
        if not isinstance(token, str) or not re.fullmatch(r"[A-Za-z0-9_:.-]{20,4096}", token):
            return None, "invalid_device_token"
        if hashlib.sha256(token.encode("ascii")).hexdigest() != candidate.id:
            return None, "token_mismatch"
        session = auth.ref(client, "sessions", key).get(transaction=tx).to_dict() or {}
        special = row.get("push_only") is True
        if session.get("account_id") != account_id or (not special and session.get("expires_at", 0) <= now):
            return None, "session_expired_or_missing"
        try:
            actor = auth.account_chain(client, tx, account_id, now)[account_id]
        except auth.AuthError:
            return None, "account_inactive"
        if session.get("session_epoch", 0) != actor.get("session_epoch", 0) or row.get("session_epoch") != actor.get("session_epoch", 0):
            return None, "session_revoked"
        prefs = client.collection("notification_preferences").document(account_id).get(transaction=tx).to_dict() or {}
        if prefs.get("enabled") is not True or not any(
                (prefs.get("categories") or {}).get(k) is True for k in topics):
            return None, "preferences_disabled"
        if special:
            from notification_devices import valid_push_grant
            if not valid_push_grant(client,tx,account_id,actor,candidate.id,row,session,prefs,now):
                return None, "session_revoked"
        if info:
            until = row["expires_at"] if special else min(row["expires_at"],session["expires_at"])
            return (key, until), None
        return token, None

    for candidate in devices.select(["expires_at"]).stream():
        if (candidate.to_dict() or {}).get("expires_at", 0) <= int(time.time()):
            yield None, "device_expired_or_changed"
        else:
            yield verify(client.transaction(), candidate)


def phone_status(client, account_id, session_key=None):
    _validate_recipient(account_id,"sales")
    devices = current = until = 0
    reasons = set()
    for meta, reason in _registrations(client, account_id, tuple(CATEGORIES), info=True):
        if reason:
            reasons.add(reason)
            continue
        devices += 1
        key, expiry = meta
        until = max(until, expiry)
        if session_key and key == session_key:
            current = max(current, expiry)
    return dict(devices=devices, expires_at=until, current_until=current,
                ready=os.getenv("IVEPLAY_NOTIFICATION_FCM_SEND")=="yes" and web_settings()["ready"],
                reasons=sorted(reasons) if not devices else [])


def readiness(client, account_id, category):
    """Aggregate registration state without initializing Firebase or sending a message."""
    _validate_recipient(account_id, category)
    eligible = candidates = 0
    diagnostics = {}
    for _, reason in _registrations(client, account_id, category):
        candidates += 1
        if reason is None:
            eligible += 1
        else:
            diagnostics[reason] = diagnostics.get(reason, 0) + 1
    if candidates == 0:
        diagnostics["no_registered_devices"] = 1
    return {"eligible": eligible, "candidates": candidates, "diagnostics": diagnostics}


def _deliver_registered_notice(client, account_id, category, notice_kind, app):
    """Shared delivery to authenticated, opted-in registrations in the supplied database."""
    import firebase_admin
    from firebase_admin import messaging
    title, body = NOTICE_TEXT[notice_kind]
    sent = failed = candidates = 0
    diagnostics = {}
    def count(reason):
        diagnostics[reason] = diagnostics.get(reason, 0) + 1
    topics = {"license_pix": ("sales","pix","activations"), "license_paid": ("sales","activations")}.get(notice_kind,category)
    for token, reason in _registrations(client, account_id, topics):
        candidates += 1
        if token is None:
            count(reason)
            continue
        try:
            messaging.send(messaging.Message(
                token=token,
                data={"kind": "iveplay_inbox_v1", "notice_kind": notice_kind},
                webpush=messaging.WebpushConfig(
                    headers={"Urgency": "high", "TTL": "300"},
                    notification=messaging.WebpushNotification(
                        title="IVEPLAY — " + title,
                        body=body,
                        icon="/static/icons/super_admin-192.png",
                        tag="iveplay-inbox-" + notice_kind,
                        renotify=True,
                        data={"kind": "iveplay_inbox_v1", "notice_kind": notice_kind}),
                )), app=app)
            sent += 1
        except (firebase_admin.exceptions.FirebaseError, ValueError) as exc:
            failed += 1
            # Only fixed categories are returned; never provider messages or tokens.
            code = getattr(exc, 'code', '')
            known = {'PERMISSION_DENIED': 'permission_denied', 'UNAUTHENTICATED': 'authentication_failed', 'NOT_FOUND': 'not_found', 'INVALID_ARGUMENT': 'invalid_argument', 'UNAVAILABLE': 'provider_unavailable', 'RESOURCE_EXHAUSTED': 'quota_exceeded'}
            count(known.get(str(code).upper(), 'provider_error'))
        if sent + failed >= 50:
            break
    if candidates == 0:
        count("no_registered_devices")
    return {"enabled": True, "sent": sent, "failed": failed, "diagnostics": diagnostics}

