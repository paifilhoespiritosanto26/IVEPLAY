"""Guarded one-time handoff for commercial checkout; not exposed via HTTP."""
import portal_release
import hmac
import re
import secrets
import time
from firestore_auth import ref
from firestore_devices import authenticated_device, digest, state
from mac_commercial_checkout_repository import CommercialCheckoutRepository
from mac_license_transition_preflight import MacTransitionError

def matches(value, pattern):
    return isinstance(value,str) and re.fullmatch(pattern,value) is not None

def token_hash(token):
    if not matches(token,r"[A-Za-z0-9_-]{43}"):
        raise MacTransitionError("Checkout proof unavailable")
    return digest(token)

def eligible(row):
    return (isinstance(row,dict)
        and matches(row.get("key_hash"),r"[a-f0-9]{64}")
        and matches(row.get("owner_id"),r"[A-Za-z0-9_-]{1,128}")
        and row.get("blocked") is False
        and not any(row.get(k) for k in ("retired","archived_at","recovery_pending"))
        and row.get("app") in ("original","pro","premium","ultra_hd")
        and row.get("license_kind") in (None,"unknown","trial","paid"))

def proof_valid(proof,row,ident,now):
    return (eligible(row) and isinstance(proof,dict)
        and proof.get("installation_id")==ident
        and proof.get("seller_id")==row.get("owner_id")
        and matches(proof.get("key_hash"),r"[a-f0-9]{64}")
        and hmac.compare_digest(proof["key_hash"],row["key_hash"])
        and type(proof.get("expires_at")) is int and proof["expires_at"]>now)

class CommercialBrowserRepository(CommercialCheckoutRepository):
    def __init__(self,client,*,clock=time.time):
        super().__init__(client)
        self.clock=clock

    def issue_ticket(self,ident,device_key):
        token=secrets.token_urlsafe(32)
        hashed=token_hash(token)
        def action(tx):
            now=int(self.clock())
            _,row=authenticated_device(self.client,tx,ident,device_key)
            if not eligible(row):
                raise MacTransitionError("Checkout proof unavailable")
            self._seller(tx,row,now)
            pointer=ref(self.client,"commercial_mac_ticket_pending",ident)
            old=(pointer.get(transaction=tx).to_dict() or {}).get("ticket_hash")
            if matches(old,r"[a-f0-9]{64}"):
                tx.delete(ref(self.client,"commercial_mac_tickets",old))
            expires=now+300
            tx.create(ref(self.client,"commercial_mac_tickets",hashed),
                {"installation_id":ident,"seller_id":row["owner_id"],
                 "key_hash":row["key_hash"],"expires_at":expires})
            tx.set(pointer,{"ticket_hash":hashed})
            return {"ticket":token,"expires_at":expires}
        return self._run(action)

    def redeem_ticket(self,ticket):
        hashed=token_hash(ticket)
        session=secrets.token_urlsafe(32)
        session_hash=token_hash(session)
        def action(tx):
            now=int(self.clock())
            ticket_ref=ref(self.client,"commercial_mac_tickets",hashed)
            proof=ticket_ref.get(transaction=tx).to_dict() or {}
            ident=proof.get("installation_id")
            if not matches(ident,r"[a-f0-9]{32}"):
                raise MacTransitionError("Checkout proof unavailable")
            pointer=ref(self.client,"commercial_mac_ticket_pending",ident)
            device=ref(self.client,"installations",ident).get(transaction=tx).to_dict()
            if (pointer.get(transaction=tx).to_dict()!={"ticket_hash":hashed}
                    or not proof_valid(proof,device,ident,now)):
                raise MacTransitionError("Checkout proof unavailable")
            self._seller(tx,device,now)
            options = portal_release.plans(device, ident)
            pending = ref(self.client,"commercial_mac_pending",ident).get(transaction=tx).to_dict()
            resume_months = None
            if pending is not None:
                oid = pending.get("order_id")
                if not matches(oid, r"[a-f0-9]{64}") or pending != {"order_id":oid}:
                    raise MacTransitionError("Pending order requires review")
                prior = ref(self.client,"commercial_mac_orders",oid).get(transaction=tx).to_dict() or {}
                term = prior.get("plan_months")
                if (prior.get("installation_id") != ident or prior.get("order_id") != oid
                        or prior.get("environment") != "production"
                        or prior.get("seller_id") != device.get("owner_id")
                        or type(term) is not int or term not in portal_release.CATALOG
                        or type(prior.get("amount_cents")) is not int
                        or prior["amount_cents"] != portal_release.CATALOG[term]):
                    raise MacTransitionError("Pending order requires review")
                if prior.get("status") in ("charge_reserved","payment_bound"):
                    resume_months = term
                    options = []
                elif prior.get("status") == "draft":
                    options = [term] if term in options else []
                else:
                    raise MacTransitionError("Pending order requires review")
            session_pointer=ref(self.client,"commercial_mac_session_pending",ident)
            previous=(session_pointer.get(transaction=tx).to_dict() or {}).get("session_hash")
            if matches(previous,r"[a-f0-9]{64}"):
                tx.delete(ref(self.client,"commercial_mac_sessions",previous))
            expires=now+1800
            tx.create(ref(self.client,"commercial_mac_sessions",session_hash),
                dict(proof,expires_at=expires))
            tx.set(session_pointer,{"session_hash":session_hash})
            tx.delete(ticket_ref)
            tx.delete(pointer)
            return {"installation_id":ident,"checkout_token":session,"expires_at":expires,
                    "available_months":options,"resume_months":resume_months,
                    "resume_order_id":oid if resume_months is not None else None}
        return self._run(action)

    def _device(self,tx,ident,key):
        hashed=token_hash(key)
        if not matches(ident,r"[a-f0-9]{32}"):
            raise MacTransitionError("Checkout proof unavailable")
        proof=ref(self.client,"commercial_mac_sessions",hashed).get(transaction=tx).to_dict()
        pointer=ref(self.client,"commercial_mac_session_pending",ident).get(transaction=tx).to_dict()
        row=ref(self.client,"installations",ident).get(transaction=tx).to_dict()
        if pointer!={"session_hash":hashed} or not proof_valid(proof,row,ident,int(self.clock())):
            raise MacTransitionError("Checkout proof unavailable")
        return row

    def read_status(self,oid,ident,key):
        def action(tx):
            _,order,device,pending=self._rows(tx,oid,ident,key)
            status=order.get("status")
            if order.get("environment")!="production":
                raise MacTransitionError("Order unavailable")
            if status in ("draft","charge_reserved","payment_bound"):
                if pending!={"order_id":oid}:
                    raise MacTransitionError("Order unavailable")
                return {"order_id":oid,"status":status,"access_granted":False}
            if status!="fulfilled":
                raise MacTransitionError("Order unavailable")
            pid=order.get("payment_id")
            if not matches(pid,r"pay_[A-Za-z0-9_-]{1,100}") or pid.startswith("pay_fixture_"):
                raise MacTransitionError("Order unavailable")
            receipt=ref(self.client,"commercial_mac_receipts",pid).get(transaction=tx).to_dict() or {}
            index=ref(self.client,"commercial_mac_payment_index",pid).get(transaction=tx).to_dict()
            expiry=order.get("fulfilled_expires_at")
            current=device.get("expires_at")
            if (index!={"order_id":oid} or receipt.get("order_id")!=oid
                    or receipt.get("payment_id")!=pid or receipt.get("installation_id")!=ident
                    or receipt.get("seller_id")!=order.get("seller_id")
                    or receipt.get("verified_payment_id")!=pid
                    or receipt.get("environment")!="production" or receipt.get("verified") is not True
                    or any(type(receipt.get(k)) is not type(order.get(k)) or receipt.get(k)!=order.get(k)
                           for k in ("plan_months","duration_days","amount_cents","external_reference"))
                    or type(order.get("amount_cents")) is not int or order["amount_cents"] not in (500,1000,2000)
                    or order.get("external_reference")!="iveplay-mac-"+oid
                    or type(receipt.get("gross_cents")) is not int or receipt["gross_cents"]!=order["amount_cents"]
                    or type(receipt.get("net_cents")) is not int or not 0<=receipt["net_cents"]<=receipt["gross_cents"]
                    or type(receipt.get("provider_fee_cents")) is not int
                    or receipt["provider_fee_cents"]!=receipt["gross_cents"]-receipt["net_cents"]
                    or receipt.get("access_granted") is not True or receipt.get("wallet_credited") is not True
                    or type(expiry) is not int or type(current) is not int
                    or device.get("license_kind")!="paid" or current<expiry):
                raise MacTransitionError("Order unavailable")
            return {"order_id":oid,"status":"fulfilled","expires_at":current,
                    "access_granted":current>int(self.clock())}
        return self._run(action)

    def read_native_status(self,ident,device_key):
        """Read commercial entitlement only. Never invoke Sandbox test access."""
        def action(tx):
            now=int(self.clock())
            _,row=authenticated_device(self.client,tx,ident,device_key)
            if (row.get("blocked") is not False or any(row.get(k) for k in
                    ("retired","archived_at","recovery_pending"))):
                raise MacTransitionError("Device unavailable")
            if (row.get("app") not in ("original","pro","premium","ultra_hd")
                    or not matches(row.get("mac"),r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")):
                raise MacTransitionError("Device unavailable")
            expiry=row.get("expires_at")
            if expiry is not None and (type(expiry) is not int or expiry<0):
                raise MacTransitionError("Device unavailable")
            return state(row,now)
        return self._run(action)
