"""Daily reminder execution lease; no scheduler or automatic activation."""
import time
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from google.cloud import firestore

ZONE = ZoneInfo("America/Sao_Paulo")
LEASE_SECONDS = 900

def claim_daily_run(client, now=None):
    now = int(time.time()) if now is None else now
    local = datetime.fromtimestamp(now, ZONE)
    if local.hour < 8:
        return None
    day = local.date().isoformat()
    owner = uuid.uuid4().hex
    doc = client.collection("private_integrations").document("subscription_reminder_daily_v1")
    @firestore.transactional
    def apply(tx):
        row = doc.get(transaction=tx).to_dict() or {}
        if row.get("day") == day and row.get("status") == "complete":
            return None
        if row.get("status") == "running" and row.get("lease_until",0) > now:
            return None
        tx.set(doc, {"day":day,"owner":owner,"status":"running","lease_until":now+LEASE_SECONDS})
        return {"day":day,"owner":owner}
    return apply(client.transaction())

def renew_lease(client, claim, now=None):
    now = int(time.time()) if now is None else now
    doc = client.collection("private_integrations").document("subscription_reminder_daily_v1")
    @firestore.transactional
    def apply(tx):
        row = doc.get(transaction=tx).to_dict() or {}
        if row.get("owner") != claim["owner"] or row.get("day") != claim["day"] or row.get("status") != "running" or row.get("lease_until",0) <= now:
            return False
        tx.update(doc, {"lease_until":now+LEASE_SECONDS})
        return True
    return apply(client.transaction())

def finish_daily_run(client, claim, success, now=None):
    now = int(time.time()) if now is None else now
    if type(success) is not bool:
        raise ValueError("Invalid completion state")
    doc = client.collection("private_integrations").document("subscription_reminder_daily_v1")
    @firestore.transactional
    def apply(tx):
        row = doc.get(transaction=tx).to_dict() or {}
        if row.get("owner") != claim["owner"] or row.get("day") != claim["day"] or row.get("status") != "running" or row.get("lease_until",0) <= now:
            return False
        tx.update(doc, {"status":"complete" if success else "failed","finished_at":now,"lease_until":0})
        return True
    return apply(client.transaction())
