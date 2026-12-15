"""Guarded commercial MAC fulfillment worker. Not mounted or scheduled.

Independent provider verification precedes an atomic Firestore transaction.
Requires separately provisioned commercial accounts, devices, orders and wallets.
Never use the synthetic database or its credentials.
"""
import hashlib
import os
import re
import time
from google.cloud import firestore
from firestore_auth import account_chain, ref
from mac_commercial_preflight import verify_commercial_configuration
from asaas_payment_reconciliation import retrieve_commercial_mac_payment
from mac_license_transition_preflight import (
    MacTransitionError, validate_mac_provider_payment,
)
from mac_production_ledger_plan import plan_production_mac_ledger


def fulfill_commercial_mac_event(client, event_key):
    project, database = verify_commercial_configuration(os.environ, client)
    if os.environ.get("IVEPLAY_COMMERCIAL_FULFILLMENT_ENABLED") != "yes":
        return {"status":"disabled"}
    if not isinstance(event_key,str) or not re.fullmatch(r"[a-f0-9]{64}",event_key):
        raise MacTransitionError("Invalid event key")
    inbox = ref(client,"commercial_mac_inbox",event_key)
    event = inbox.get().to_dict() or {}
    pid, oid, eid = (event.get(k) for k in ("payment_id","order_id","event_id"))
    if (event.get("environment") != "production"
            or event.get("event") != "PAYMENT_RECEIVED"
            or event.get("status") not in ("verified","fulfilled")
            or not isinstance(eid,str)
            or hashlib.sha256(("mac-production-event:"+eid).encode()).hexdigest()!=event_key
            or not isinstance(pid,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",pid)
            or pid.startswith("pay_fixture_")
            or not isinstance(oid,str) or not re.fullmatch(r"[a-f0-9]{64}",oid)):
        raise MacTransitionError("Invalid verified event")
    order_ref = ref(client,"commercial_mac_orders",oid)
    order = order_ref.get().to_dict() or {}
    if (order.get("order_id")!=oid or order.get("payment_id")!=pid
            or order.get("status") not in ("payment_bound","fulfilled")):
        raise MacTransitionError("Order unavailable")
    payment = retrieve_commercial_mac_payment(pid)
    validated, receipt = validate_mac_provider_payment(payment,order)
    seller, ident = validated["seller_id"], validated["installation_id"]
    fid = hashlib.sha256(("mac-production:"+pid).encode()).hexdigest()
    now = int(time.time())

    @firestore.transactional
    def apply(tx):
        def read(doc):
            return doc.get(transaction=tx).to_dict()
        marker = read(ref(client,"system","commercial_guard"))
        if (marker != {"purpose":"iveplay-commercial","project":project,
                       "database":database,"synthetic_data_only":False}
                or ref(client,"system","homologation_guard").get(transaction=tx).exists):
            raise RuntimeError("Commercial guard changed")
        current = read(inbox)
        if current != event or read(order_ref)!=order:
            return {"status":"changed_retry"}
        if read(ref(client,"commercial_mac_payment_index",pid)) != {"order_id":oid}:
            raise MacTransitionError("Payment index mismatch")
        evidence = read(ref(client,"commercial_mac_verified_evidence",pid))
        if (not isinstance(evidence,dict)
                or any(type(evidence.get(k)) is not type(v) or evidence.get(k)!=v
                       for k,v in receipt.items())
                or type(evidence.get("verified_at")) is not int
                or not 0 < evidence["verified_at"] <= now):
            raise MacTransitionError("Independent evidence mismatch")
        deposit_ref = ref(client,"commercial_mac_deposits",pid)
        settled_ref = ref(client,"commercial_mac_receipts",pid)
        event_ref = ref(client,"credit_events",fid)
        sale_ref = ref(client,"activation_sales",fid)
        notice_ref = ref(client,"notification_inboxes",seller).collection("items").document(fid)
        deposit, settled, credit_event, sale, notice = map(
            read,(deposit_ref,settled_ref,event_ref,sale_ref,notice_ref))
        notice_fields = {
            "title":"Pagamento PIX confirmado",
            "body":"Uma venda de licença IVEPLAY foi concluída. Consulte sua carteira.",
            "category":"sales", "environment":"production",
            "notice_kind":"sales", "fulfillment_id":fid,
        }
        push_fields={"commercial_push_pending":True,
                     "commercial_push_seller_id":seller,
                     "commercial_push_fulfillment_id":fid}
        if order["status"]=="fulfilled":
            expected = dict(receipt,access_granted=True,wallet_credited=True)
            if (not all(isinstance(x,dict) for x in (deposit,settled,credit_event,sale))
                    or any(type(settled.get(k)) is not type(v) or settled.get(k)!=v for k,v in expected.items())
                    or order.get("fulfillment_id")!=fid
                    or deposit.get("fulfillment_id")!=fid or deposit.get("payment_id")!=pid
                    or deposit.get("order_id")!=oid or deposit.get("seller_id")!=seller
                    or deposit.get("amount_cents")!=receipt["net_cents"]
                    or credit_event.get("payment_id")!=pid or credit_event.get("order_id")!=oid
                    or credit_event.get("installation_id")!=ident
                    or credit_event.get("actor_id")!=seller
                    or sale.get("event_id")!=fid or sale.get("seller_id")!=seller
                    or sale.get("installation_id")!=ident
                    or type(credit_event.get("expires_at")) is not int
                    or order.get("fulfilled_expires_at")!=credit_event["expires_at"]):
                raise MacTransitionError("Inconsistent settled payment")
            if (not isinstance(notice,dict)
                    or any(notice.get(k)!=v for k,v in notice_fields.items())):
                raise MacTransitionError("Missing or inconsistent sale notification")
            expiry=credit_event["expires_at"]
            if event["status"]=="fulfilled":
                if event.get("expires_at")!=expiry:
                    raise MacTransitionError("Inconsistent fulfilled event")
            else:
                tx.update(inbox,dict(push_fields,status="fulfilled",expires_at=expiry))
            return {"status":"fulfilled","replayed":True,"expires_at":expiry}
        if event["status"]!="verified" or any(x is not None for x in (deposit,settled,credit_event,sale,notice)):
            raise MacTransitionError("Conflicting prior fulfillment")
        chain = account_chain(client,tx,seller,now)
        if any(x.get("source")=="hosted_panel_sandbox_login" for x in chain.values()):
            raise MacTransitionError("Synthetic account unavailable")
        device_ref = ref(client,"installations",ident)
        credits_ref = ref(client,"credit_wallets",seller)
        wallet_ref = ref(client,"commercial_wallets",seller)
        pending_ref = ref(client,"commercial_mac_pending",ident)
        plan=plan_production_mac_ledger(validated,dict(order,status="payment_verified"),
            receipt,read(device_ref),chain[seller],read(credits_ref),read(pending_ref),
            read(wallet_ref),deposit,now)
        expiry=plan["device_update"]["expires_at"]
        tx.update(device_ref,plan["device_update"])
        if plan["credit_wallet_update"]:
            tx.update(credits_ref,plan["credit_wallet_update"])
        tx.update(wallet_ref,plan["seller_wallet_update"])
        tx.create(deposit_ref,plan["deposit"])
        tx.create(settled_ref,dict(receipt,access_granted=True,wallet_credited=True))
        tx.create(event_ref,dict(plan["credit_event"],**validated,order_id=oid))
        tx.create(sale_ref,plan["sale"])
        tx.create(notice_ref,dict(notice_fields,created_at=now,read=False,push_pending=False))
        tx.update(order_ref,{"status":"fulfilled","fulfillment_id":fid,"fulfilled_expires_at":expiry})
        tx.update(inbox,dict(push_fields,status="fulfilled",expires_at=expiry))
        tx.delete(pending_ref)
        return {"status":"fulfilled","replayed":False,"expires_at":expiry}

    return apply(client.transaction())
