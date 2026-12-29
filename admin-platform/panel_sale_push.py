"""Deliver verified sale alerts through the linked panel's own opted-in devices."""
import os
import time
from contextlib import closing


def panel_push_enabled():
    return (not os.getenv("FIRESTORE_EMULATOR_HOST")
            and all(os.getenv(name) == "yes" for name in (
                "IVEPLAY_FOUNDER_SALE_INBOX", "IVEPLAY_NOTIFICATION_FCM_SEND",
                "IVEPLAY_NOTIFICATION_DEVICE_REGISTRY"))
            and os.getenv("IVEPLAY_COMMERCIAL_FCM_ENABLED") != "yes")


def deliver_panel_sale(commercial, seller, fid):
    from commercial_resellers import roots, owner_valid, private_client
    from founder_sale_inbox import panel_binding, verified_labels
    from firestore_auth import account_chain
    from notification_fcm import send_notice

    snapshots = {}
    if (not panel_push_enabled() or not owner_valid(commercial, seller)
            or fid not in dict(verified_labels(commercial, seller, [fid], snapshots))):
        return {"status": "manual_review"}
    panel, root = roots()
    recipient = panel
    if seller != root:
        account = commercial.collection("accounts").document(seller).get(
            timeout=3, retry=None).to_dict() or {}
        recipient = account.get("panel_id")
    if not recipient:
        return {"status": "manual_review"}
    with closing(private_client()) as db:
        chain = account_chain(db, None, recipient, int(time.time()))
        if panel not in chain or panel_binding(db, None, recipient, chain[recipient]) != seller:
            return {"status": "manual_review"}
        # No token crosses databases. send_notice checks the registration and selected payment topics.
        extra = {"details": snapshots[fid]} if recipient == panel and snapshots.get(fid) else {}
        return send_notice(db, recipient, "sales", notice_kind="license_pix", **extra)
