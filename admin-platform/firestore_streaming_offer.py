"""Optional seller offers. No provider calls, payment or real provisioning."""
import time
from google.cloud import firestore
import firestore_auth as auth
from firestore_devices import authenticated_device
from firestore_permissions import ROLES
from firestore_streaming_trial_state import trial_projection

def save_offer(client, token, enabled, monthly_price_cents=None):
    if type(enabled) is not bool:
        raise ValueError("Invalid enabled flag")
    if enabled and (type(monthly_price_cents) is not int or not 1 <= monthly_price_cents <= 10000000):
        raise ValueError("Invalid monthly price")
    if not enabled and monthly_price_cents is not None:
        raise ValueError("Disabled offer must not include price")
    @firestore.transactional
    def apply(tx):
        ident, actor = auth.session_actor(client, tx, token, int(time.time()))
        if actor["role"] not in ROLES:
            raise auth.AuthError("Forbidden")
        row = {"enabled":enabled, "monthly_price_cents":monthly_price_cents, "duration_days":30}
        tx.set(auth.ref(client,"iptv_offers",ident),row)
        return row
    return apply(client.transaction())

def read_offer(client, token):
    @firestore.transactional
    def apply(tx):
        ident,_ = auth.session_actor(client,tx,token,int(time.time()))
        return auth.ref(client,"iptv_offers",ident).get(transaction=tx).to_dict() or {"enabled":False,"monthly_price_cents":None,"duration_days":30}
    return apply(client.transaction())

def device_offer(client, ident, key):
    @firestore.transactional
    def apply(tx):
        _,device = authenticated_device(client,tx,ident,key)
        hidden = {"enabled":False,"trial_available":False,"subscription_available":False}
        owner = device.get("owner_id")
        if not owner or device.get("blocked"):
            return hidden
        try:
            auth.account_chain(client,tx,owner,int(time.time()))
        except auth.AuthError:
            return hidden
        row = auth.ref(client,"iptv_offers",owner).get(transaction=tx).to_dict() or {}
        if not row.get("enabled"):
            return hidden
        trial = auth.ref(client,"iptv_trials",ident).get(transaction=tx).to_dict()
        return {"enabled":True,"monthly_price_cents":row["monthly_price_cents"],"duration_days":30,
                "trial":trial_projection(trial,device,int(time.time())),
                "trial_available":False,"subscription_available":False}
    return apply(client.transaction())
