"""Bridge a newly committed Mercado Pago license to its own private panel."""
from contextlib import closing
import hashlib
import logging
import os
import time


def deliver(db, seller, oid, now, *, pix=False, details=None):
    if os.getenv("IVEPLAY_FOUNDER_SALE_INBOX") != "yes":
        return
    from commercial_resellers import roots, owner_valid, private_client
    from founder_sale_inbox import panel_binding
    from firestore_auth import account_chain
    from notification_fcm import send_notice
    from google.cloud import firestore

    root, commercial = roots()
    if not root or not commercial or not owner_valid(db, seller):
        return
    owner = root
    if seller != commercial:
        account = db.collection("accounts").document(seller).get(timeout=3, retry=None)
        owner = (account.to_dict() or {}).get("panel_id")
    if not owner:
        return
    from founder_details import display
    kind = "license_pix" if pix else "license_paid"
    view = display(kind, details) if owner == root else {}
    body = (view["title"] + " • " + view["body"] if view else
            "Licença ativada pelo Mercado Pago. Consulte sua carteira.")
    key = "mp_" + hashlib.sha256(oid.encode()).hexdigest()
    with closing(private_client()) as private:
        @firestore.transactional
        def create(tx):
            chain = account_chain(private, tx, owner, int(time.time()))
            if root not in chain or panel_binding(private, tx, owner, chain[owner]) != seller:
                return False
            doc = private.collection("notification_inboxes").document(owner).collection("items").document(key)
            if doc.get(transaction=tx).exists:
                return False
            tx.create(doc, dict(category="sales", title="Venda de licença",
                                body=body,
                                created_at=now, read=False, push_pending=False))
            return True
        if create(private.transaction()):
            result = send_notice(private, owner, "sales", notice_kind=kind, details=details if owner == root else None)
            logging.warning("mp_sale_push accepted=%s reasons=%s",result.get("sent",0),
                            sorted((result.get("diagnostics") or {}).keys()))
