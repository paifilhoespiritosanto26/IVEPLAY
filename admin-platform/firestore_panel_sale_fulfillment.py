"""Internal emulator fulfillment only; no real payment, email delivery or wallet credit."""
import re
import time
from google.cloud import firestore
from firestore_auth import AuthError, ref, digest, username_key, account_chain
from firestore_permissions import can_create_panel
from firestore_wallet_simulation import _guard

def fulfill_fixture_order(client, order_id, event_id):
    _guard(client)
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ValueError("Invalid order")
    if not isinstance(event_id,str) or not re.fullmatch(r"fixture_[A-Za-z0-9_-]{1,80}",event_id):
        raise ValueError("Only synthetic events accepted")
    account_id=digest("sim-panel-account:"+order_id)[:32]
    @firestore.transactional
    def apply(tx):
        now=int(time.time())
        order_ref=ref(client,"sim_panel_sale_orders",order_id)
        order=order_ref.get(transaction=tx).to_dict()
        event=ref(client,"sim_panel_sale_payment_events",digest(event_id)).get(transaction=tx).to_dict()
        if not order or order.get("status")!="paid_simulation" or order.get("payment_enabled") is not False or not event or event.get("source")!="synthetic_fixture" or event.get("order_id")!=order_id or event.get("charge_id")!=order.get("charge_id") or event.get("amount_cents")!=order.get("price_cents") or event.get("currency")!="BRL":
            raise AuthError("Payment evidence unavailable")
        charge=ref(client,"sim_panel_sale_charges",order["charge_id"]).get(transaction=tx).to_dict()
        if not charge or charge.get("status")!="paid_simulation" or charge.get("payment_enabled") is not False or charge.get("seller_id")!=order["seller_id"] or charge.get("order_id")!=order_id or charge.get("amount_cents")!=order["price_cents"] or charge.get("currency")!="BRL":
            raise AuthError("Charge mismatch")
        receipt_ref=ref(client,"sim_panel_sale_fulfillments",order_id)
        receipt=receipt_ref.get(transaction=tx).to_dict()
        if receipt:
            if receipt.get("account_id")!=account_id or receipt.get("event_id_hash")!=digest(event_id):
                raise AuthError("Fulfillment conflict")
            return receipt
        registration_ref=ref(client,"sim_panel_sale_registrations",order_id)
        registration=registration_ref.get(transaction=tx).to_dict()
        if not registration or registration.get("order_id")!=order_id or registration.get("status")!="pending_payment_simulation":
            raise AuthError("Registration unavailable")
        paid_at=order.get("paid_at")
        if (type(paid_at) is not int or paid_at<=0 or paid_at>now
                or charge.get("paid_at")!=paid_at or event.get("created_at")!=paid_at
                or any(type(row.get("expires_at")) is not int or row["expires_at"]<=paid_at
                       for row in (order,charge,registration))):
            raise AuthError("Invalid payment timing")
        seller=order["seller_id"]
        chain=account_chain(client,tx,seller,now)
        if not can_create_panel(chain[seller]["role"],order["role"]):
            raise AuthError("Forbidden")
        days=order["days"]
        if order["mode"]=="monthly":
            if type(days) is not int or not 1<=days<=31:
                raise AuthError("Invalid plan")
            expiry=now+days*86400
        elif order["mode"]=="credits" and days is None:
            expiry=None
        else:
            raise AuthError("Invalid plan")
        if expiry is not None and any(a.get("expires_at") is not None and expiry>a["expires_at"] for a in chain.values()):
            raise AuthError("Panel exceeds superior validity")
        index=ref(client,"usernames",username_key(registration["username"]))
        email_index=ref(client,"account_emails",digest(registration["email"]))
        account_ref=ref(client,"accounts",account_id)
        if index.get(transaction=tx).exists or email_index.get(transaction=tx).exists or account_ref.get(transaction=tx).exists:
            raise AuthError("Account identifier unavailable")
        tx.create(index,{"account_id":account_id})
        tx.create(email_index,{"account_id":account_id})
        tx.create(account_ref,{"id":account_id,"parent_id":seller,"role":order["role"],"mode":order["mode"],
                  "username":registration["username"],"password_hash":registration["password_hash"],
                  "full_name":registration["full_name"],"email":registration["email"],"whatsapp":registration["whatsapp"],
                  "status":"pending_email","email_verified":False,"expires_at":expiry,"created_at":now,
                  "source":"panel_sale_simulation"})
        result={"order_id":order_id,"account_id":account_id,"event_id_hash":digest(event_id),
                "status":"pending_email","payment_enabled":False,"wallet_credited":False}
        tx.create(receipt_ref,result)
        tx.update(registration_ref,{"status":"fulfilled_simulation","password_hash":firestore.DELETE_FIELD})
        tx.update(order_ref,{"fulfillment_status":"pending_email","account_id":account_id})
        tx.create(ref(client,"audit_events",digest("panel-sale-fulfilled:"+order_id)),{"actor_id":seller,"target_id":account_id,"action":"panel.sale_simulated_fulfillment","created_at":now})
        return result
    return apply(client.transaction())
