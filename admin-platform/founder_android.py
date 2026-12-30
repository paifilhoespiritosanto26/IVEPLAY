"""Private, revocable, read-only notification feed for individually authorized panels."""
import founder_details
import panel_push_scope as scope
import hashlib
import hmac
import os
import re
import secrets
import time
import threading
import logging

from flask import jsonify, request
from google.cloud import firestore

import firestore_auth as auth
from drive_founder_access import require_drive_founder
from firestore_contention import retry_conflict

DAYS = 90
WINDOW = 96
RETENTION = 86400
HEX = re.compile(r"[0-9a-f]{64}")
TOPICS = {
    "license_pix": ("sales", "activations", "pix"),
    "license_paid": ("sales", "activations"),
    "player_registered": ("customers",),
    "stream_paid": ("sales",), "stream_request": ("sales",), "stream_trial_ready": ("sales",),
    "stream_month_ready": ("sales",), "stream_review": ("sales",),
    "subscription_renewed": ("renewals",), "expiry_manual": ("renewals",),
    **{f"expiry_{day}": ("renewals",) for day in (0, 1, 3, 7)},
    **{k: (k,) for k in ("messages","credits","customers","activations","sales",
                         "withdrawals","renewals","pix")},
}


def link(client):
    return client.collection("private_integrations").document("founder_android_v1")


def seller_link(client, uid):
    return client.collection("panel_android_grants").document(auth.digest(uid))


def device_index(client, key):
    return client.collection("panel_android_devices").document(key)


def lookup(client, tx, key):
    # Existing founder credentials and rows stay in their original location.
    doc=link(client)
    row=doc.get(transaction=tx).to_dict() or {}
    if row.get("device")==key:
        return doc,row
    idx=device_index(client,key).get(transaction=tx).to_dict() or {}
    uid=idx.get("owner")
    if not uid:
        return doc,{}
    doc=seller_link(client,uid)
    row=doc.get(transaction=tx).to_dict() or {}
    if row.get("device")!=key or row.get("owner")!=uid or not row.get("reseller"):
        return doc,{}
    return doc,row


def permitted(prefs, kind):
    return prefs.get("enabled") is True and (kind == "test" or any(
        (prefs.get("categories") or {}).get(topic) is True for topic in TOPICS.get(kind, ())))


def active(client, tx, row, now):
    uid, sid = row.get("owner"), row.get("session")
    if (not uid or not isinstance(sid, str) or not HEX.fullmatch(sid)
            or not now < row.get("until", 0) <= now + DAYS * 86400):
        return None
    def read(group, key):
        return auth.ref(client, group, key).get(transaction=tx).to_dict() or {}
    session = read("sessions", sid)
    actor = read("accounts", uid)
    prefs = read("notification_preferences", uid)
    # The push-only grant is separate from the shorter admin login. Deleting the
    # login or changing the password/notification epoch revokes the grant.
    if (session.get("account_id") != uid or actor.get("status") != "active"
            or bool(row.get("reseller")) != (actor.get("role") in scope.SELLERS)
            or not scope.authorized(client,tx,uid,actor,now)
            or (actor.get("expires_at") is not None and actor["expires_at"] <= now)
            or actor.get("session_epoch",0) != row.get("epoch")
            or session.get("session_epoch",0) != row.get("epoch")
            or prefs.get("enabled") is not True or prefs.get("push_epoch",0) != row.get("opt_in")):
        return None
    return prefs


def append(row, kind, now, details=None):
    item = dict(id=secrets.token_hex(16), kind=kind, at=now)
    safe = founder_details.clean(details)
    if safe:
        item["details"] = safe
    events = [x for x in row.get("events", []) if x.get("at", 0) > now - RETENTION]
    return (events + [item])[-WINDOW:]


def publish(client, recipient, kind, details=None):
    """Only allowlisted event fields, never credentials, full MACs or payment references."""
    if kind not in TOPICS or os.getenv("IVEPLAY_NOTIFICATION_DEVICE_REGISTRY") != "yes":
        return
    @firestore.transactional
    def record(tx):
        root=(auth.ref(client,"system","super_admin").get(transaction=tx).to_dict() or {}).get("account_id")
        doc=link(client) if recipient==root else seller_link(client,recipient)
        row = doc.get(transaction=tx).to_dict() or {}
        if row.get("owner") != recipient:
            return
        now = int(time.time())
        prefs = active(client, tx, row, now)
        if prefs and permitted(prefs, kind):
            tx.update(doc, {"events":append(row, kind, now, details)})
            return row.get("fcm")
    return retry_conflict(lambda:record(client.transaction()))


def delayed_check(client, device, ticket):
    """One-shot diagnostic. Never retain the HTTP request or login token."""
    @firestore.transactional
    def release(tx):
        doc,row=lookup(client,tx,device)
        now = int(time.time())
        if (row.get("pending_check") != ticket or row.get("device") != device
                or now - row.get("checked", 0) > 30 or not row.get("fcm")
                or not active(client, tx, row, now)):
            return None
        tx.update(doc, {"events": append(row, "test", now), "pending_check": None})
        return row["fcm"]

    try:
        token = retry_conflict(lambda: release(client.transaction()))
        if token:
            from notification_fcm import wake_phone
            wake_phone(token)
    except Exception as exc:
        logging.warning("founder_delayed_check failed=%s", type(exc).__name__)


def register(app, client):
    def reply(status=200, **data):
        response = jsonify(**data)
        response.headers["Cache-Control"] = "private, no-store"
        return response, status

    @app.post("/api/notifications/android")
    @app.post("/api/founder/android")
    def android_control():
        header = request.headers.get("Authorization","")
        reseller=request.path=="/api/notifications/android"
        if not reseller and header.startswith("Device "):
            if not HEX.fullmatch(header[7:]) or not request.content_length:
                return reply(403,error="forbidden")
            if not 0 < (request.content_length or 0) <= 4096:
                return reply(400,error="invalid")
            body=request.get_json(silent=True)
            if (not isinstance(body,dict) or set(body)!={"fcm"} or
                    not isinstance(body["fcm"],str) or not re.fullmatch(r"[A-Za-z0-9_:-]{32,3072}",body["fcm"])):
                return reply(400,error="invalid")
            key=hashlib.sha256(header[7:].encode("ascii")).hexdigest()
            @firestore.transactional
            def bind(tx):
                doc,row=lookup(client,tx,key)
                if not hmac.compare_digest(row.get("device",""),key) or not active(client,tx,row,int(time.time())):
                    return reply(403,error="forbidden")
                if row.get("fcm")!=body["fcm"]:
                    tx.update(doc,{"fcm":body["fcm"]})
                return reply(connected=True)
            return retry_conflict(lambda:bind(client.transaction()))
        if not re.fullmatch(r"Bearer [a-zA-Z0-9_-]{43}", header):
            return reply(403, error="forbidden")
        if not 0 < (request.content_length or 0) <= 512:
            return reply(400, error="invalid")
        data=request.get_json(silent=True)
        if (not isinstance(data,dict) or set(data)!={"action","device"}
                or data["action"] not in ("authorize_90_days","refresh","verify","verify_5s","disconnect")
                or not isinstance(data["device"],str) or not HEX.fullmatch(data["device"])):
            return reply(400, error="invalid")
        action, device = data["action"], data["device"]
        now=int(time.time())
        @firestore.transactional
        def change(tx):
            uid=(scope.seller if reseller else require_drive_founder)(client,tx,header[7:],now)
            doc=seller_link(client,uid) if reseller else link(client)
            old=doc.get(transaction=tx).to_dict() or {}
            same=old.get("owner")==uid and old.get("device")==device
            if action=="disconnect":
                if same:
                    if reseller:
                        idx=device_index(client,device)
                        if (idx.get(transaction=tx).to_dict() or {}).get("owner")==uid:
                            tx.delete(idx)
                    tx.delete(doc)
                return reply(connected=False)
            valid=same and bool(active(client,tx,old,now))
            if action in ("verify","verify_5s"):
                if not valid:
                    return reply(409,error="not_paired")
                if now - old.get("checked",0)<60:
                    return reply(429,error="wait")
                if action=="verify_5s":
                    if not old.get("fcm") or os.getenv("IVEPLAY_NOTIFICATION_FCM_SEND")!="yes":
                        return reply(409,error="push_not_ready")
                    ticket=secrets.token_hex(16)
                    tx.update(doc,dict(checked=now,pending_check=ticket))
                    return {"timer":ticket}
                events=append(old,"test",now)
                tx.update(doc,dict(events=events,checked=now))
                return {"response":reply(connected=True, check=events[-1]["id"]), "target":old.get("fcm")}
            if action=="refresh" and not valid:
                return reply(connected=False, other=not same and bool(active(client,tx,old,now)))
            pref=auth.ref(client,"notification_preferences",uid).get(transaction=tx).to_dict() or {}
            if pref.get("enabled") is not True:
                return reply(409,error="preferences")
            session=auth.digest(header[7:])
            current=auth.ref(client,"sessions",session).get(transaction=tx).to_dict()
            until=now+DAYS*86400
            holder_doc,holder=lookup(client,tx,device)
            if holder and holder.get("owner")!=uid and active(client,tx,holder,now):
                return reply(409,error="device_unavailable")
            if reseller:
                previous=old.get("device")
                if previous and previous!=device:
                    idx=device_index(client,previous)
                    if (idx.get(transaction=tx).to_dict() or {}).get("owner")==uid:
                        tx.delete(idx)
                tx.set(device_index(client,device),{"owner":uid})
            if holder and holder.get("owner")!=uid and holder_doc!=doc:
                # An expired or revoked grant must not mask the replacement.
                tx.delete(holder_doc)
                if not reseller: tx.delete(device_index(client,device))
            tx.set(doc,dict(owner=uid,device=device,session=session,reseller=reseller,epoch=current.get("session_epoch",0),
                            opt_in=pref.get("push_epoch",0),until=until,
                            checked=old.get("checked",0) if valid else 0,
                            pending_check=old.get("pending_check") if valid else None,
                            events=old.get("events",[]) if valid else [], fcm=old.get("fcm") if valid else None))
            return reply(connected=True,expires_at=until)
        result=retry_conflict(lambda:change(client.transaction()))
        if isinstance(result,dict):
            if "timer" in result:
                timer=threading.Timer(5,delayed_check,args=(client,device,result["timer"]))
                timer.daemon=True
                timer.start()
                return reply(202,scheduled=True,delay=5)
            response,token=result["response"],result["target"]
            if token:
                from notification_fcm import wake_phone
                wake_phone(token)
            return response
        return result

    @app.get("/api/founder/android/events")
    def android_events():
        header=request.headers.get("Authorization","")
        if not header.startswith("Device ") or not HEX.fullmatch(header[7:]):
            return reply(403,error="forbidden")
        key=hashlib.sha256(header[7:].encode("ascii")).hexdigest()
        now=int(time.time())
        detailed = request.headers.get("X-Ive-Alert-Details") == "1"
        @firestore.transactional
        def read(tx):
            _,row=lookup(client,tx,key)
            if not hmac.compare_digest(row.get("device",""),key):
                return None
            prefs=active(client,tx,row,now)
            if not prefs:
                return None
            events=[founder_details.phone_event(e, detailed) for e in row.get("events",[])[-WINDOW:]
                    if 0 <= now-e.get("at",0)<RETENTION and permitted(prefs,e.get("kind"))
                    and isinstance(e.get("id"),str) and re.fullmatch("[0-9a-f]{32}",e["id"])]
            return dict(expires_at=row["until"], events=events, _seller=bool(row.get("reseller")))
        result=read(client.transaction(read_only=True))
        if not result:
            return reply(403,error="forbidden")
        monitor=app.extensions.get("panel_monitor")
        if not result.pop("_seller") and monitor:
            result["health"]=monitor.report()
        return reply(**result)
