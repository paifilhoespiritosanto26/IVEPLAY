"""Commercial sale push dispatcher. Commercial or linked panel delivery.

A durable inbox notice remains authoritative. A single attempt is claimed
before external delivery; ambiguous delivery is not automatically repeated.
"""
import os
import re
import time
from google.cloud import firestore
from firestore_auth import ref, account_chain
from mac_commercial_preflight import verify_commercial_configuration
from panel_sale_push import panel_push_enabled, deliver_panel_sale
from notification_fcm import _deliver_registered_notice


def _commercial_fcm(project):
    import firebase_admin
    from firebase_admin import credentials
    name = "iveplay-commercial-notifications"
    try:
        app = firebase_admin.get_app(name)
    except ValueError:
        cred = credentials.Certificate("/etc/secrets/iveplay-commercial-fcm.json")
        if cred.project_id != project:
            raise RuntimeError("Commercial FCM project mismatch")
        try:
            app = firebase_admin.initialize_app(cred, {"projectId":project}, name=name)
        except ValueError:
            app = firebase_admin.get_app(name)
    if app.project_id != project:
        raise RuntimeError("Commercial FCM project mismatch")
    return app


def dispatch_commercial_sale_notice(client, seller, fid):
    project, database = verify_commercial_configuration(os.environ, client)
    panel_mode = panel_push_enabled()
    if not panel_mode and os.environ.get("IVEPLAY_COMMERCIAL_FCM_ENABLED") != "yes":
        return {"status":"disabled"}
    if (not isinstance(seller,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",seller)
            or not isinstance(fid,str) or not re.fullmatch(r"[a-f0-9]{64}",fid)):
        raise ValueError("Invalid commercial notice identity")
    notice = ref(client,"notification_inboxes",seller).collection("items").document(fid)
    app = None if panel_mode else _commercial_fcm(project)

    @firestore.transactional
    def claim(tx):
        marker=ref(client,"system","commercial_guard").get(transaction=tx).to_dict()
        if (marker != {"purpose":"iveplay-commercial","project":project,
                       "database":database,"synthetic_data_only":False}
                or ref(client,"system","homologation_guard").get(transaction=tx).exists):
            raise RuntimeError("Commercial guard changed")
        row=notice.get(transaction=tx).to_dict() or {}
        sale=ref(client,"activation_sales",fid).get(transaction=tx).to_dict() or {}
        if (row.get("environment")!="production" or row.get("category")!="sales"
                or row.get("notice_kind")!="sales" or row.get("fulfillment_id")!=fid
                or sale.get("event_id")!=fid or sale.get("seller_id")!=seller):
            return "manual_review"
        if "commercial_push_attempted_at" in row:
            return "unchanged"
        if panel_mode:
            created = row.get("created_at")
            if type(created) is not int or created > time.time():
                return "manual_review"
            if time.time() - created > 900:
                return "expired"
        chain=account_chain(client,tx,seller,int(time.time()))
        if any(v.get("source")=="hosted_panel_sandbox_login" for v in chain.values()):
            return "manual_review"
        tx.update(notice,{"commercial_push_attempted_at":int(time.time()),
                          "commercial_push_status":"attempting"})
        return "claimed"

    decision=claim(client.transaction())
    if decision!="claimed":
        return {"status":decision}
    try:
        result=(deliver_panel_sale(client,seller,fid) if panel_mode else
                _deliver_registered_notice(client,seller,"sales","sales",app))
        sent=result.get("sent",0)
        if type(sent) is not int or sent < 0:
            raise RuntimeError("Invalid delivery result")
        status="accepted" if sent else "not_delivered"
        if result.get("status") == "manual_review":
            status="manual_review"
        if panel_mode and not sent:
            import logging
            logging.getLogger(__name__).warning("Panel sale push %s reasons=%s", status,
                                                sorted(result.get("diagnostics", {})))
    except Exception:
        status,sent="uncertain",0
    # If this update fails, the claimed attempt still prevents duplicate sends.
    notice.update({"commercial_push_status":status,"commercial_push_sent":sent})
    return {"status":status,"sent":sent}
