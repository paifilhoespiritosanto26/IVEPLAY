"""Firestore pilot: atomic annual activation. Not wired into the live API.
Run only against a dedicated emulator until migration and access tests pass.
"""
import time
import hashlib
import re
from google.cloud import firestore
from firestore_auth import account_chain, AuthError
from firestore_permissions import has_intrinsic_unlimited_credits

class ActivationError(Exception):
    pass

def activate_annual(client, actor_id, installation_id, request_id, sale_cents=0, cost_cents=0, timestamp=None, *, plan_months=None, sandbox_order_id=None):
    from firestore_devices import MAC_LICENSE_PLANS
    if plan_months is not None and (type(plan_months) is not int or plan_months not in MAC_LICENSE_PLANS):
        raise ActivationError("Invalid MAC plan")
    duration_days = MAC_LICENSE_PLANS[plan_months][0] if plan_months is not None else 365
    if plan_months is not None and (sale_cents != 0 or cost_cents != 0):
        raise ActivationError("Plan amounts are set by the server")
    if not isinstance(request_id,str) or not 16 <= len(request_id) <= 64 or not all(c.isascii() and (c.isalnum() or c in "_-") for c in request_id):
        raise ActivationError("Invalid request ID")
    if any(type(v) is not int or not 0 <= v <= 100000000 for v in (sale_cents,cost_cents)):
        raise ActivationError("Invalid amount")
    if sandbox_order_id is not None:
        from firestore_wallet_simulation import _guard
        _guard(client)
        if (not isinstance(sandbox_order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",sandbox_order_id)
                or request_id!=hashlib.sha256(("mac-sandbox:"+sandbox_order_id).encode()).hexdigest()
                or plan_months is None or timestamp is not None):
            raise ActivationError("Invalid simulated checkout")
    t=int(time.time()) if timestamp is None else timestamp
    def ref(collection, key):
        return client.collection(collection).document(key)
    account=ref("accounts",actor_id)
    device=ref("installations",installation_id)
    wallet=ref("credit_wallets",actor_id)
    event=ref("credit_events",request_id)
    sale=ref("activation_sales",request_id)
    @firestore.transactional
    def apply(tx):
        try:
            a=account_chain(client,tx,actor_id,t)[actor_id]
        except AuthError as exc:
            raise ActivationError("Inactive account") from exc
        role=a["role"]
        d=device.get(transaction=tx).to_dict()
        if (not d or d.get("owner_id")!=actor_id or d.get("blocked")
                or d.get("retired") or d.get("archived_at") or d.get("recovery_pending")
                or d.get("license_kind")=="founder_permanent"):
            raise ActivationError("Device unavailable")
        w=wallet.get(transaction=tx).to_dict() or {}
        unlimited=has_intrinsic_unlimited_credits(role,a) or (w.get("unlimited_until") or 0)>t
        actual_sale = MAC_LICENSE_PLANS[plan_months][1] if plan_months is not None else sale_cents
        actual_cost = (0 if unlimited else 250) if plan_months is not None else cost_cents
        old=event.get(transaction=tx).to_dict()
        checkout_ref = None
        if sandbox_order_id is not None:
            checkout_ref=ref("activation_checkout_orders",sandbox_order_id)
            order=checkout_ref.get(transaction=tx).to_dict() or {}
            binding=ref("private_asaas_mac_orders",sandbox_order_id).get(transaction=tx).to_dict() or {}
            payment_id=binding.get("payment_id")
            if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
                raise ActivationError("Missing simulated payment")
            receipt=ref("private_asaas_mac_receipts",payment_id).get(transaction=tx).to_dict() or {}
            index=ref("private_asaas_mac_payment_ids",payment_id).get(transaction=tx).to_dict() or {}
            expected={"seller_id":actor_id,"installation_id":installation_id,"plan_months":plan_months,
                      "duration_days":duration_days}
            gross,net,fee=(receipt.get(k) for k in ("gross_cents","net_cents","provider_fee_cents"))
            verified=receipt.get("verified_at")
            if (index.get("order_id")!=sandbox_order_id or binding.get("order_id")!=sandbox_order_id
                    or binding.get("status")!="bound" or binding.get("environment")!="sandbox"
                    or binding.get("billing_type")!="PIX"
                    or binding.get("external_reference")!="iveplay-mac-"+sandbox_order_id
                    or receipt.get("order_id")!=sandbox_order_id or receipt.get("payment_id")!=payment_id
                    or receipt.get("environment")!="sandbox" or receipt.get("access_granted") is not False
                    or receipt.get("wallet_credited") is not False
                    or any(row.get(k)!=v for row in (order,binding,receipt) for k,v in expected.items())
                    or any(row.get("amount_cents")!=actual_sale for row in (order,binding))
                    or any(type(v) is not int or v<0 for v in (gross,net,fee))
                    or gross!=actual_sale or net+fee!=gross
                    or type(verified) is not int or type(order.get("created_at")) is not int
                    or type(order.get("expires_at")) is not int
                    or not order["created_at"]<=verified<order["expires_at"] or verified>t):
                raise ActivationError("Invalid simulated payment evidence")
            if old:
                if (order.get("status")!="fulfilled_simulation" or order.get("fulfillment_id")!=request_id
                        or order.get("access_granted") is not False):
                    raise ActivationError("Simulated fulfillment conflict")
            else:
                pointer=ref("activation_order_pending",installation_id).get(transaction=tx).to_dict() or {}
                keys=("key_hash","license_expires_at","app","mac","currency","operation")
                if (order.get("status")!="sandbox_charge_bound" or pointer.get("order_id")!=sandbox_order_id
                        or order.get("access_granted") is not False or order.get("payment_available") is not False
                        or any(k not in binding or binding[k]!=order.get(k) for k in keys)
                        or d.get("key_hash")!=binding["key_hash"] or d.get("expires_at")!=binding["license_expires_at"]
                        or d.get("app")!=binding["app"] or d.get("mac")!=binding["mac"]
                        or binding["currency"]!="BRL" or d.get("recovery_pending")
                        or binding["operation"]!=("renewal" if d.get("license_kind")=="paid" else "activation")):
                    raise ActivationError("Simulated checkout is no longer current")
        if old:
            if old.get("sandbox_order_id")!=sandbox_order_id:
                raise ActivationError("Request ID conflict")
            if any(old.get(k)!=v for k,v in {"actor_id":actor_id,"installation_id":installation_id,"action":"activation","sale_cents":actual_sale,"cost_cents":actual_cost}.items()):
                raise ActivationError("Request ID conflict")
            if old.get("plan_months") != plan_months:
                raise ActivationError("Request ID conflict")
            return {"ok":True,"replayed":True,"expires_at":old["expires_at"]}
        balance=w.get("balance",0)
        if not unlimited and (type(balance) is not int or balance<1):
            raise ActivationError("Insufficient credits")
        expiry=max(t,d.get("expires_at") or 0)+duration_days*86400
        if not unlimited:
            tx.update(wallet,{"balance":balance-1})
        tx.update(device,{"expires_at":expiry,"trial_started_at":d.get("trial_started_at") or t,"license_kind":"paid",**({"last_plan_months":plan_months} if plan_months is not None else {})})
        tx.create(event,{"actor_id":actor_id,"source_id":actor_id,"installation_id":installation_id,"quantity":1,"action":"activation",**({"sandbox_order_id":sandbox_order_id} if sandbox_order_id is not None else {}),"created_at":t,"expires_at":expiry,"sale_cents":actual_sale,"cost_cents":actual_cost,**({"plan_months":plan_months,"duration_days":duration_days} if plan_months is not None else {})})
        tx.create(sale,{"event_id":request_id,"seller_id":actor_id,"installation_id":installation_id,"sale_cents":actual_sale,"cost_cents":actual_cost,"created_at":t,**({"plan_months":plan_months,"duration_days":duration_days} if plan_months is not None else {})})
        tx.create(ref("audit_events","activation_"+request_id),{"actor_id":actor_id,"action":"client.annual_activation","target_id":installation_id,"created_at":t})
        if checkout_ref is not None:
            tx.update(checkout_ref,{"status":"fulfilled_simulation","fulfillment_id":request_id,
                                    "simulated_expires_at":expiry,"access_granted":False})
        return {"ok":True,"expires_at":expiry}
    return apply(client.transaction())


def fulfill_mac_sandbox_order(client, order_id):
    """Disposable emulator only. A verified receipt grants a simulated license once.
    No public endpoint, live device access, or spendable wallet credit.
    """
    from firestore_wallet_simulation import _guard
    _guard(client)
    if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
        raise ActivationError("Invalid simulated checkout")
    binding=client.collection("private_asaas_mac_orders").document(order_id).get().to_dict() or {}
    actor,installation,months=(binding.get(k) for k in ("seller_id","installation_id","plan_months"))
    if (not isinstance(actor,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",actor)
            or not isinstance(installation,str) or not re.fullmatch(r"[a-f0-9]{32}",installation)
            or type(months) is not int or months not in (3,6,12)):
        raise ActivationError("Invalid simulated checkout")
    request_id=hashlib.sha256(("mac-sandbox:"+order_id).encode()).hexdigest()
    return activate_annual(client,actor,installation,request_id,plan_months=months,sandbox_order_id=order_id)
