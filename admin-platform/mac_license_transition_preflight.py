"""Read-only preflight for MAC checkout license transitions.

No Firestore writes, no wallet changes, no external calls. A successful
preflight is NOT authorization to grant access; the caller must independently
verify the production payment and recheck all records atomically.
"""
import re


class MacTransitionError(ValueError):
    pass


class PixCostBlocked(MacTransitionError):
    pass


BASE_PLANS = {3: (90, 500), 6: (180, 1000), 12: (365, 2000)}
PIX_PRICING = "pix79_v1"
PIX_PLANS = {m:(days,amount+79) for m,(days,amount) in BASE_PLANS.items()}


def price_table(version):
    if version is None:
        return BASE_PLANS
    if version == PIX_PRICING:
        return PIX_PLANS
    raise MacTransitionError("Invalid pricing version")


def preflight_mac_transition(validated, order, receipt, prior_event=None):
    if not all(isinstance(x, dict) for x in (validated, order, receipt)):
        raise MacTransitionError("Missing checkout records")
    # Sandbox receipts must NEVER activate real devices.
    if (validated.get("environment") != "production"
            or order.get("environment") != "production"
            or receipt.get("environment") != "production"):
        raise MacTransitionError("Production-only license transition")
    payment_id = validated.get("payment_id")
    order_id = order.get("order_id")
    if (not isinstance(payment_id, str)
            or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id)
            or not isinstance(order_id, str)
            or not re.fullmatch(r"[a-f0-9]{64}", order_id)):
        raise MacTransitionError("Invalid transaction identity")
    expected_reference = "iveplay-mac-" + order_id
    if (validated.get("external_reference") != expected_reference
            or order.get("external_reference") != expected_reference
            or receipt.get("external_reference") != expected_reference):
        raise MacTransitionError("Checkout reference mismatch")
    fields = ("seller_id", "installation_id", "plan_months",
              "duration_days", "amount_cents")
    # Validate each record independently; equality alone accepts missing fields
    # and Python's bool/int and float/int equivalence.
    plans = price_table(order.get("pricing_version"))
    for row in (validated, order, receipt):
        seller, installation = row.get("seller_id"), row.get("installation_id")
        months, days, cents = (row.get(k) for k in
                               ("plan_months", "duration_days", "amount_cents"))
        if (not isinstance(seller, str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller)
                or not isinstance(installation, str)
                or not re.fullmatch(r"[a-f0-9]{32}", installation)
                or any(type(v) is not int for v in (months, days, cents))
                or plans.get(months) != (days, cents)):
            raise MacTransitionError("Invalid MAC checkout terms")
    if (any(order.get(k) != validated.get(k) or receipt.get(k) != validated.get(k)
            for k in fields)
            or order.get("payment_id") != payment_id
            or receipt.get("payment_id") != payment_id
            or receipt.get("order_id") != order_id
            or receipt.get("verified") is not True
            or order.get("status") != "payment_verified"):
        raise MacTransitionError("Unverified checkout state")
    if receipt.get("verified_payment_id") != payment_id:
        raise MacTransitionError("Payment receipt identity mismatch")
    if prior_event is not None:
        if not isinstance(prior_event, dict):
            raise MacTransitionError("Invalid previous event")
        if (prior_event.get("payment_id") != payment_id
                or prior_event.get("order_id") != order_id
                or any(prior_event.get(k) != validated.get(k) for k in fields)):
            raise MacTransitionError("Conflicting duplicate payment")
        if (receipt.get("access_granted") is not True
                or receipt.get("wallet_credited") is not True):
            raise MacTransitionError("Replayed event has inconsistent fulfillment state")
        return {"replayed": True, "payment_id": payment_id, "order_id": order_id}
    if receipt.get("access_granted") is not False or receipt.get("wallet_credited") is not False:
        raise MacTransitionError("Payment receipt already fulfilled")
    return {"replayed": False, "payment_id": payment_id, "order_id": order_id}


def plan_mac_device_transition(validated, order, receipt, device, now):
    """Calculate a first fulfillment from fresh server-side snapshots only.

    The caller must independently verify payment and invoke this inside the
    same transaction that writes the license, credit event and wallet.
    This function has no side effects.
    """
    preflight_mac_transition(validated, order, receipt)
    if type(now) is not int or now <= 0 or not isinstance(device, dict):
        raise MacTransitionError("Invalid fulfillment snapshot")
    if (device.get("owner_id") != validated["seller_id"]
            or device.get("blocked") is not False
            or any(device.get(k) for k in ("retired", "archived_at", "recovery_pending"))
            or device.get("license_kind") not in (None, "trial", "paid", "unknown")
            or device.get("app") not in ("original", "pro", "premium", "ultra_hd")):
        raise MacTransitionError("Device unavailable for payment fulfillment")
    # The order must bind the installation's state at checkout, preventing
    # an old payment from applying after transfer or another renewal.
    for key, current in (("key_hash", device.get("key_hash")),
                         ("app", device.get("app")), ("mac", device.get("mac")),
                         ("license_expires_at", device.get("expires_at"))):
        if key not in order or order[key] != current:
            raise MacTransitionError("Device state changed after checkout")
    if (not isinstance(device.get("key_hash"), str)
            or not re.fullmatch(r"[a-f0-9]{64}", device["key_hash"])
            or not isinstance(device.get("mac"), str)
            or not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", device["mac"])):
        raise MacTransitionError("Invalid device identity")
    expiry = device.get("expires_at")
    if expiry is not None and (type(expiry) is not int or expiry < 0):
        raise MacTransitionError("Invalid device expiry")
    # Newly registered legacy devices have no license_kind until first use.
    if device.get("license_kind") is None and (expiry is not None or device.get("trial_started_at") is not None):
        raise MacTransitionError("Ambiguous legacy device license")
    operation = "renewal" if device.get("license_kind") == "paid" else "activation"
    if order.get("operation") != operation:
        raise MacTransitionError("Checkout operation changed")
    start = device.get("trial_started_at")
    if start is not None and (type(start) is not int or not 0 < start <= now):
        raise MacTransitionError("Invalid device trial state")
    return {"license_kind": "paid",
            "expires_at": max(now, expiry or 0) + validated["duration_days"] * 86400,
            "last_plan_months": validated["plan_months"],
            "trial_started_at": start or now}


def validate_mac_provider_payment(payment, order):
    """Normalize independently retrieved provider data against a trusted order.

    Not a network client or authorization boundary. Never pass webhook data
    here as proof of payment. The caller must retrieve from production Asaas.
    """
    from decimal import Decimal
    if not isinstance(payment, dict) or not isinstance(order, dict):
        raise MacTransitionError("Missing provider payment or order")
    order_id, payment_id, customer = (order.get(k) for k in
                                      ("order_id", "payment_id", "customer_id"))
    if (order.get("environment") != "production"
            or not isinstance(order_id, str) or not re.fullmatch(r"[a-f0-9]{64}", order_id)
            or not isinstance(payment_id, str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}", payment_id)
            or not isinstance(customer, str) or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", customer)
            or order.get("external_reference") != "iveplay-mac-" + order_id
            or order.get("billing_type") != "PIX"):
        raise MacTransitionError("Invalid production payment binding")
    if (payment.get("id") != payment_id or payment.get("status") != "RECEIVED"
            or payment.get("deleted") is not False or payment.get("billingType") != "PIX"
            or payment.get("customer") != customer
            or payment.get("externalReference") != order["external_reference"]):
        raise MacTransitionError("Provider payment not verified")
    def cents(field):
        value = payment.get(field)
        if type(value) not in (int, Decimal) or not Decimal(value).is_finite():
            raise MacTransitionError("Invalid provider amount")
        value = Decimal(value) * 100
        if value < 0 or value != value.to_integral_value():
            raise MacTransitionError("Invalid provider amount")
        return int(value)
    gross, net = cents("value"), cents("netValue")
    if type(order.get("amount_cents")) is not int or gross != order["amount_cents"] or not 0 < gross or not 0 <= net <= gross:
        raise MacTransitionError("Provider amount mismatch")
    fields = ("environment", "payment_id", "seller_id", "installation_id",
              "plan_months", "duration_days", "amount_cents", "external_reference")
    validated = {k: order.get(k) for k in fields}
    receipt = dict(validated, order_id=order_id, verified=True,
                   verified_payment_id=payment_id, access_granted=False,
                   wallet_credited=False, gross_cents=gross, net_cents=net,
                   provider_fee_cents=gross-net)
    preflight_mac_transition(validated, dict(order, status="payment_verified"), receipt)
    return validated, receipt


def plan_mac_fulfillment(validated, order, receipt, device, account, credits,
                         pending_order, now):
    """Pure preparation of the license, credit debit and sale records.

    Requires fresh transaction snapshots and an independently verified
    production receipt. The caller must validate the full account hierarchy
    and commit the financial deposit and fulfillment atomically. No writes.
    """
    import hashlib
    update = plan_mac_device_transition(validated, order, receipt, device, now)
    seller, ident = validated["seller_id"], validated["installation_id"]
    if not all(isinstance(x, dict) for x in (account, credits, pending_order)):
        raise MacTransitionError("Missing fulfillment snapshots")
    if (account.get("role") not in ("super_admin", "chef_master", "ultra_master", "master_revenda")
            or account.get("status") != "active"
            or account.get("source") == "hosted_panel_sandbox_login"):
        raise MacTransitionError("Seller unavailable")
    expiry = account.get("expires_at")
    if expiry is not None and (type(expiry) is not int or expiry <= now):
        raise MacTransitionError("Seller expired")
    if (credits.get("account_id") != seller
            or pending_order.get("order_id") != order["order_id"]
            or order.get("currency") != "BRL"):
        raise MacTransitionError("Fulfillment binding mismatch")
    balance, unlimited_until = credits.get("balance"), credits.get("unlimited_until")
    if (type(balance) is not int or balance < 0
            or (unlimited_until is not None and
                (type(unlimited_until) is not int or unlimited_until < 0))):
        raise MacTransitionError("Invalid credit wallet")
    unlimited = (account["role"] in ("super_admin", "chef_master")
                 or (unlimited_until or 0) > now)
    if not unlimited and balance < 1:
        raise MacTransitionError("Insufficient credits")
    gross, net, fee = (receipt.get(k) for k in
                       ("gross_cents", "net_cents", "provider_fee_cents"))
    if (any(type(v) is not int or v < 0 for v in (gross, net, fee))
            or gross != validated["amount_cents"] or net + fee != gross):
        raise MacTransitionError("Invalid verified financial evidence")
    request_id = hashlib.sha256(("mac-production:" + validated["payment_id"]).encode()).hexdigest()
    terms = {"plan_months": validated["plan_months"],
             "duration_days": validated["duration_days"], "sale_cents": gross,
             "cost_cents": 0 if unlimited else 250}
    return {
        "request_id": request_id,
        "device_update": update,
        "credit_wallet_update": {} if unlimited else {"balance": balance - 1},
        "credit_event": dict(terms, actor_id=seller, source_id=seller,
                             installation_id=ident, quantity=1, action="activation",
                             created_at=now, expires_at=update["expires_at"]),
        "sale": dict(terms, event_id=request_id, seller_id=seller,
                     installation_id=ident, created_at=now),
        "financial_evidence": {"payment_id": validated["payment_id"],
                               "order_id": order["order_id"], "seller_id": seller,
                               "gross_cents": gross, "net_cents": net,
                               "provider_fee_cents": fee},
    }
