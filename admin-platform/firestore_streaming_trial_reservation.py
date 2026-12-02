"""Internal reservation of supplier trials. No HTTP route or outbound calls."""
import time
import uuid
from google.cloud import firestore
import firestore_auth as auth
from firestore_devices import authenticated_device
from firestore_streaming_supplier_adapter import prepare_request

def reserve_trial(client, ident, key):
    request_id = uuid.uuid4().hex
    now = int(time.time())
    @firestore.transactional
    def apply(tx):
        _, device = authenticated_device(client, tx, ident, key)
        owner = device.get("owner_id")
        if not owner:
            raise PermissionError("Unpaired device")
        auth.account_chain(client, tx, owner, now)
        offer = auth.ref(client, "iptv_offers", owner).get(transaction=tx).to_dict() or {}
        supplier = auth.ref(client, "iptv_supplier_drafts", owner).get(transaction=tx).to_dict() or {}
        req = prepare_request(device, owner, supplier.get("owner_id"), request_id,
                              offer.get("enabled"), supplier.get("status") == "validated")
        doc = auth.ref(client, "iptv_trials", ident)
        existing = doc.get(transaction=tx).to_dict()
        if existing is not None:
            if existing.get("owner_id") != owner or existing.get("app") != req.app:
                raise PermissionError("Trial ownership mismatch")
            return {"created": False, "status": existing.get("status")}
        tx.create(doc, {"owner_id": owner, "app": req.app, "request_id": req.request_id,
                        "status": "pending", "created_at": now, "expires_at": None})
        return {"created": True, "status": "pending", "request_id": req.request_id}
    return apply(client.transaction())
