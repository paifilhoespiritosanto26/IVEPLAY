"""Transactional inbox helper for trusted internal events; no payment or account mutation."""
import hashlib
import re
import time
from google.cloud import firestore
import firestore_auth as auth

MESSAGES = {
    "pix": ("PIX recebido", "Consulte os recebimentos na sua carteira."),
    "sales": ("Nova venda", "Consulte os detalhes da venda no painel."),
    "customers": ("Novo cliente", "Consulte seus clientes cadastrados."),
    "renewals": ("Aviso de renovação", "Consulte as assinaturas próximas do vencimento."),
    "withdrawals": ("Atualização de saque", "Consulte o andamento na sua carteira."),
    "activations": ("Atualização de ativação", "Consulte o gerenciamento de clientes.")
}

def create_notice(client, account_id, category, event_key):
    """Call only after a trusted business event has been durably recorded."""
    if not isinstance(account_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", account_id):
        raise ValueError("Invalid recipient")
    if not isinstance(category, str) or category not in MESSAGES:
        raise ValueError("Invalid category")
    if not isinstance(event_key, str) or not re.fullmatch(r"[A-Za-z0-9_:-]{1,256}", event_key):
        raise ValueError("Invalid event key")
    ident = hashlib.sha256((account_id + ":" + category + ":" + event_key).encode()).hexdigest()
    @firestore.transactional
    def apply(tx):
        now = int(time.time())
        auth.account_chain(client, tx, account_id, now)
        doc = client.collection("notification_inboxes").document(account_id).collection("items").document(ident)
        if doc.get(transaction=tx).exists:
            return {"created": False, "id": ident}
        prefs = client.collection("notification_preferences").document(account_id).get(transaction=tx).to_dict() or {}
        title, body = MESSAGES[category]
        tx.create(doc, {"title": title, "body": body, "category": category,
                        "created_at": now, "read": False,
                        "push_pending": prefs.get("enabled") is True and (prefs.get("categories") or {}).get(category) is True})
        return {"created": True, "id": ident}
    return apply(client.transaction())
