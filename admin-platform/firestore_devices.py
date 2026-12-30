"""Firestore device registration, pairing and license control pilot."""
import hashlib
import hmac
import re
import secrets
import time
import uuid
from google.cloud import firestore
from firestore_auth import ref, session_actor, AuthError
from firestore_referrals import resolve_in_transaction, ReferralError

APPS={"original","premium","pro","ultra_hd"}

class DeviceError(Exception):
    pass

class MissingInstallation(DeviceError):
    """No record on this database. Never used for a key mismatch."""

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def validate_key(key):
    if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key):
        raise DeviceError("Invalid device key")

def state(row,t):
    start = row.get("trial_started_at")
    expiry = row.get("expires_at")
    kind = row.get("license_kind")
    # A permanent founder license is never inferred from a missing expiry or
    # from a client-supplied field. It requires a separately provisioned,
    # server-controlled authorization marker on a PRO installation.
    founder_authorized = (
        row.get("app") == "pro"
        and kind == "founder_permanent"
        and "expires_at" in row and expiry is None
        and not row.get("archived_at")
        and type(row.get("founder_authorized_at")) is int
        and 0 < row["founder_authorized_at"] <= t
        and row.get("founder_authorization_source") == "admin_verified_v1"
        and not row.get("blocked")
        and not row.get("retired")
        and not row.get("recovery_pending")
    )
    if kind == "founder_permanent" and not founder_authorized:
        kind = "unknown"
    elif not founder_authorized and kind not in ("trial", "paid"):
        kind = "trial" if start is not None and expiry == start + 3 * 86400 else "unknown"
    active = founder_authorized or (kind in ("trial", "paid") and not row["blocked"] and (expiry or 0) > t)
    return dict(
        recovery_pending=bool(row.get("recovery_pending", False)),
        license_kind="founder_permanent" if founder_authorized else kind,
        mac=row["mac"], app=row["app"], active=active,
        blocked=bool(row["blocked"]), expires_at=expiry,
        trial_available=row.get("license_kind") != "founder_permanent" and not founder_authorized and not row["blocked"]
            and not row.get("trial_restricted", False)
            and not row.get("recovery_pending", False)
            and start is None and (expiry or 0) <= t,
        trial_used=start is not None, server_time=t)

def register(client,product,key,referral_code=None,*,automatic_trial=False,verified_device_subject=None,registration_hint=None, registration_trial_preview=False, clean_install_pilot=False, repeat_clean_pilot=False, customer_trial_preview=False, catalog_trial=False):
    if type(catalog_trial) is not bool or (catalog_trial and (
            registration_hint is None or referral_code is not None or automatic_trial
            or registration_trial_preview or clean_install_pilot or customer_trial_preview
            or verified_device_subject is not None)):
        raise DeviceError("Invalid first registration policy")
    if type(automatic_trial) is not bool:
        raise DeviceError("Invalid trial policy")
    if product not in APPS:
        raise DeviceError("Invalid app")
    validate_key(key)
    # Internal test seam only: a caller must independently verify a persistent
    # device subject. A client-supplied Android ID or App Check alone is not proof.
    # No public HTTP route passes this parameter.
    if verified_device_subject is not None:
        if not isinstance(verified_device_subject,str) or not re.fullmatch(r"[0-9a-f]{64}",verified_device_subject):
            raise DeviceError("Invalid verified device subject")
        if not client.project.startswith("demo-"):
            raise DeviceError("Persistent trial index is emulator preview only")
    # Trial preview remains isolated: client hints are not authenticated device identities.
    if type(registration_trial_preview) is not bool or (registration_trial_preview and (registration_hint is None or not client.project.startswith('demo-') or not __import__('os').environ.get('FIRESTORE_EMULATOR_HOST'))):
        raise DeviceError('Registration trial preview requires emulator')
    # Untrusted correlation hint: trial restriction only, never authentication.
    if registration_hint is not None and (automatic_trial or verified_device_subject is not None or not isinstance(registration_hint,str) or not re.fullmatch(r'[0-9a-f]{64}',registration_hint)):
        raise DeviceError('Invalid registration hint')
    if type(clean_install_pilot) is not bool or (clean_install_pilot and (registration_hint is None or registration_trial_preview or referral_code is not None)):
        raise DeviceError('Invalid clean installation pilot')
    if type(repeat_clean_pilot) is not bool or (repeat_clean_pilot and (not clean_install_pilot or product != 'pro')):
        raise DeviceError('Invalid repeat pilot scope')
    # Separate bounded synthetic customer admission from the legacy single-device pilot.
    if type(customer_trial_preview) is not bool or (customer_trial_preview and (registration_hint is None or clean_install_pilot or registration_trial_preview or referral_code is not None)):
        raise DeviceError("Invalid customer trial preview")
    ident=uuid.uuid4().hex
    mac="02:"+":".join(f"{b:02X}" for b in secrets.token_bytes(5))
    t=int(time.time())
    key_hash=digest(key)
    @firestore.transactional
    def apply(tx):
        index=ref(client,"device_keys",digest(product+":"+key_hash))
        existing=index.get(transaction=tx).to_dict()
        if existing:
            if existing.get("revoked") is True:
                raise DeviceError("Installation key revoked")
            row=ref(client,"installations",existing["id"]).get(transaction=tx).to_dict()
            if not row:
                raise DeviceError("Invalid device index")
            return {"id":existing["id"],"mac":row["mac"],"attributed":row.get("owner_id") is not None}
        hint_index = None
        hint_seen = False
        hint_record = None
        if registration_hint is not None:
            hint_index = ref(client,'registration_hint_index',digest('v1:'+product+':'+registration_hint))
            hint_record = hint_index.get(transaction=tx).to_dict()
            hint_seen = hint_record is not None
        pilot_guard = None
        pilot_grant = False
        previous_doc = None
        if clean_install_pilot:
            marker = ref(client,'system','homologation_guard').get(transaction=tx).to_dict()
            if marker != {'purpose':'iveplay-homologation','project':'iveplay','database':'(default)','synthetic_data_only':True}:
                raise DeviceError('Synthetic pilot required')
            pilot_guard = ref(client,'system','clean_install_'+product+'_trial_v1')
            previous = pilot_guard.get(transaction=tx).to_dict()
            scoped = ref(client,'system','scoped_pro_trial_grant_v1').get(transaction=tx).exists if product == 'pro' else False
            pilot_grant = not previous and not scoped and not (hint_record or {}).get('trial_started_at') and not repeat_clean_pilot
            if repeat_clean_pilot and previous and not scoped:
                pilot_guard = ref(client,'system','clean_install_pro_trial_v2')
                used = pilot_guard.get(transaction=tx).exists
                old_doc = ref(client,'installations',previous['installation_id'])
                old = old_doc.get(transaction=tx).to_dict()
                if not used and old and old.get('app') == 'pro' and old.get('owner_id') is None and old.get('license_kind') == 'trial' and not old.get('blocked') and old.get('trial_started_at') == previous.get('started_at') and old.get('expires_at') == previous.get('expires_at') and (hint_record or {}).get('trial_started_at') == previous.get('started_at') and (hint_record or {}).get('trial_expires_at') == previous.get('expires_at'):
                    pilot_grant = True
                    previous_doc = old_doc
        customer_guard = None
        customer_count = 0
        customer_grant = False
        if customer_trial_preview:
            marker = ref(client,"system","homologation_guard").get(transaction=tx).to_dict()
            if marker != {"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True}:
                raise DeviceError("Synthetic pilot required")
            customer_guard = ref(client,"system","customer_trial_preview_"+product+"_v1")
            customer_count = (customer_guard.get(transaction=tx).to_dict() or {}).get("count",0)
            if type(customer_count) is not int or not 0 <= customer_count <= 5:
                raise DeviceError("Invalid customer trial budget")
            customer_grant = not hint_seen and customer_count < 5
        trial_index = None
        if verified_device_subject is not None:
            trial_index = ref(client,"persistent_trial_index",digest("v1:"+product+":"+verified_device_subject))
            if trial_index.get(transaction=tx).exists:
                # Recognition is not authorization: do not reveal or transfer
                # the existing MAC or issue another trial with a different key.
                raise DeviceError("Existing installation requires verified recovery")
        mi=ref(client,"device_macs",digest(product+":"+mac))
        if mi.get(transaction=tx).exists:
            raise DeviceError("Registration collision; retry")
        seller=resolve_in_transaction(client,tx,referral_code,product,t) if referral_code is not None else None
        if catalog_trial and not hint_seen and not seller:
            from player_notices import root, record as notify_player
            notify_player(client, tx, root(client,tx), "player_registered", ident, t,
                          dict(app=product, mac=mac), t+3*86400)
        tx.create(index,{"id":ident})
        tx.create(mi,{"id":ident})
        record = dict(id=ident,app=product,mac=mac,key_hash=key_hash,owner_id=seller['seller_id'] if seller else None,referral_code=seller['code'] if seller else None,created_at=t,trial_started_at=None,expires_at=None,blocked=False)
        if registration_hint is not None:
            # The hint can deny an additional trial, never recover an existing identity.
            # A repeated hint never grants access to another installation.
            record.update(trial_restricted=True, repeat_registration=hint_seen, registration_hint_index_id=hint_index.id)
            if ((registration_trial_preview or catalog_trial) and not hint_seen) or pilot_grant or customer_grant:
                record.update(trial_started_at=t, expires_at=t+3*86400, license_kind='trial')
        if automatic_trial:
            record.update(trial_started_at=t,expires_at=t+3*86400,license_kind="trial")
        if seller and record.get("license_kind")=="trial":
            from player_notices import record as notify_player
            notify_player(client,tx,seller["seller_id"],"player_registered",ident,t,
                          record,record["expires_at"],attributed=True)
        tx.create(ref(client,"installations",ident),record)
        if customer_grant:
            tx.set(customer_guard,{"count":customer_count+1})
        if pilot_grant:
            tx.create(pilot_guard, {'installation_id':ident,'started_at':t,'expires_at':t+3*86400})
            if previous_doc is not None:
                tx.update(previous_doc, {'blocked':True})
            elif hint_seen:
                tx.update(hint_index, {'trial_started_at':t,'trial_expires_at':t+3*86400})
        if hint_index is not None and not hint_seen:
            hint_data = {'app':product}
            if registration_trial_preview or catalog_trial or pilot_grant or customer_grant:
                hint_data.update(trial_started_at=t, trial_expires_at=t+3*86400)
            tx.create(hint_index,hint_data)
        if trial_index is not None:
            tx.create(trial_index,{"id":ident,"trial_started_at":record["trial_started_at"],"app":product})
        if seller:
            tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":seller["seller_id"],"action":"client.referral","target_id":ident,"created_at":t})
        return {"id":ident,"mac":mac,"attributed":seller is not None}
    return apply(client.transaction())

def recover_verified_device_subject(client, product, subject, new_key):
    """Emulator-only recovery seam for independently authenticated device subjects.

    Never call from a route using a client-asserted Android ID or App Check alone.
    The original trial, MAC and seller binding remain unchanged.
    """
    if not client.project.startswith("demo-") or product not in APPS:
        raise DeviceError("Recovery preview unavailable")
    if not isinstance(subject,str) or not re.fullmatch(r"[0-9a-f]{64}",subject):
        raise DeviceError("Recovery unavailable")
    validate_key(new_key)
    new_hash=digest(new_key)
    @firestore.transactional
    def apply(tx):
        binding=ref(client,"persistent_trial_index",digest("v1:"+product+":"+subject)).get(transaction=tx).to_dict()
        if not binding or binding.get("app")!=product:
            raise DeviceError("Recovery unavailable")
        ident=binding["id"]
        doc=ref(client,"installations",ident)
        row=doc.get(transaction=tx).to_dict()
        if not row or row.get("app")!=product or row.get("blocked") or row.get("retired") or row.get("trial_started_at")!=binding.get("trial_started_at"):
            raise DeviceError("Recovery unavailable")
        new_ref=ref(client,"device_keys",digest(product+":"+new_hash))
        new_index=new_ref.get(transaction=tx).to_dict()
        mac_index=ref(client,"device_macs",digest(product+":"+row["mac"])).get(transaction=tx).to_dict()
        if mac_index!={"id":ident}:
            raise DeviceError("Recovery unavailable")
        if row.get("key_hash")==new_hash and new_index=={"id":ident}:
            return {"id":ident,"mac":row["mac"],"app":product}
        if new_index is not None:
            raise DeviceError("Recovery unavailable")
        old_ref=ref(client,"device_keys",digest(product+":"+row["key_hash"]))
        if old_ref.get(transaction=tx).to_dict()!={"id":ident}:
            raise DeviceError("Recovery unavailable")
        tx.set(old_ref,{"id":ident,"revoked":True})
        tx.create(new_ref,{"id":ident})
        tx.update(doc,{"key_hash":new_hash,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":firestore.DELETE_FIELD})
        tx.delete(ref(client,"device_claim_codes",ident))
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"client.verified_device_preview_recovery","target_id":ident,"created_at":int(time.time())})
        return {"id":ident,"mac":row["mac"],"app":product}
    return apply(client.transaction())


def authenticated_device(client,tx,ident,key):
    validate_key(key)
    if not isinstance(ident,str) or not re.fullmatch(r"[0-9a-f]{32}",ident):
        raise DeviceError("Invalid device")
    doc=ref(client,"installations",ident)
    snapshot=doc.get(transaction=tx)
    if not snapshot.exists:
        raise MissingInstallation("Invalid device credentials")
    row=snapshot.to_dict()
    if not row or not hmac.compare_digest(row["key_hash"],digest(key)):
        raise DeviceError("Invalid device credentials")
    return doc,row

def _hosted_sandbox_test_state(client, tx, ident, row, now, base):
    """Read-only test entitlement, never a commercial license or wallet write."""
    import os
    from panel_registry import customer_service
    if (customer_service() or os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_TEST_ACCESS_ENABLED") != "yes"
            or os.environ.get("FIRESTORE_EMULATOR_HOST")
            or base["active"] or row.get("blocked") or row.get("retired")
            or row.get("archived_at") or row.get("recovery_pending")
            or row.get("license_kind") in ("paid", "founder_permanent")
            or ident != os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID")):
        return base
    try:
        if _mac_browser_checkout_scope(client, tx, ident) != ident:
            return base
        pointer = ref(client,"activation_order_pending",ident).get(transaction=tx).to_dict() or {}
        order_id = pointer.get("order_id")
        if not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id):
            return base
        order = ref(client,"activation_checkout_orders",order_id).get(transaction=tx).to_dict() or {}
        binding = ref(client,"private_asaas_mac_orders",order_id).get(transaction=tx).to_dict() or {}
        payment_id = binding.get("payment_id")
        if (order.get("status") != "sandbox_charge_bound" or order.get("access_granted") is not False
                or order.get("payment_available") is not False or binding.get("status") != "bound"
                or binding.get("order_id") != order_id or binding.get("environment") != "sandbox"
                or binding.get("billing_type") != "PIX" or binding.get("external_reference") != "iveplay-mac-"+order_id
                or not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id)):
            return base
        quote = _activation_quote_in_transaction(client,tx,row,now,order.get("plan_months"))
        expected = {**{k:quote[k] for k in ("app","mac","currency","operation","amount_cents","duration_days","plan_months")},
                    "installation_id":ident,"seller_id":row["owner_id"],"key_hash":row["key_hash"],
                    "license_expires_at":row.get("expires_at")}
        if quote["operation"] != "activation" or any(order.get(k)!=v or binding.get(k)!=v for k,v in expected.items()):
            return base
        index = ref(client,"private_asaas_mac_payment_ids",payment_id).get(transaction=tx).to_dict() or {}
        receipt = ref(client,"private_asaas_mac_receipts",payment_id).get(transaction=tx).to_dict() or {}
        evidence = {"order_id":order_id,"payment_id":payment_id,"installation_id":ident,
                    "seller_id":row["owner_id"],"environment":"sandbox","access_granted":False,
                    "wallet_credited":False,"gross_cents":quote["amount_cents"],
                    "duration_days":quote["duration_days"],"plan_months":quote["plan_months"]}
        verified = receipt.get("verified_at")
        net, fee = receipt.get("net_cents"),receipt.get("provider_fee_cents")
        if (index.get("order_id")!=order_id or any(receipt.get(k)!=v for k,v in evidence.items())
                or type(verified) is not int or not 0<verified<=now
                or type(net) is not int or type(fee) is not int or min(net,fee)<0
                or net+fee!=quote["amount_cents"]):
            return base
        expires = verified + quote["duration_days"]*86400
        if expires <= now:
            return base
        # The legacy APK understands active/paid; this response is scoped to
        # the synthetic installation. The stored commercial license is untouched.
        return {**base,"active":True,"license_kind":"paid","expires_at":expires,
                "trial_available":False,"homologation_only":True}
    except (DeviceError,AuthError):
        return base


def status(client,ident,key):
    @firestore.transactional
    def apply(tx):
        _,row=authenticated_device(client,tx,ident,key)
        now=int(time.time())
        return _hosted_sandbox_test_state(client,tx,ident,row,now,state(row,now))
    return apply(client.transaction())


MAC_LICENSE_PLANS = {3: (90, 500), 6: (180, 1000), 12: (365, 2000)}

def _activation_quote_in_transaction(client, tx, row, t, plan_months=12):
    if row.get("license_kind") == "founder_permanent":
        raise DeviceError("founder_license_not_for_sale")
    if type(plan_months) is not int or plan_months not in MAC_LICENSE_PLANS:
        raise DeviceError("Invalid MAC plan")
    duration_days, plan_cents = MAC_LICENSE_PLANS[plan_months]
    from firestore_auth import account_chain
    seller = row.get("owner_id")
    if not isinstance(seller, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", seller):
        raise DeviceError("seller_not_linked")
    if (row.get("blocked") or row.get("retired") or row.get("archived_at")
            or row.get("recovery_pending") or row.get("app") not in APPS):
        raise DeviceError("Activation quote unavailable")
    try:
        account_chain(client, tx, seller, t)
    except AuthError as exc:
        raise DeviceError("seller_account_unavailable") from exc
    offer = ref(client, "seller_profiles", seller).get(transaction=tx).to_dict() or {}
    amount = offer.get("annual_price_cents")
    public_id = offer.get("public_id")
    if (offer.get("enabled") is not True or type(amount) is not int
            or not 1 <= amount <= 10000000 or not isinstance(public_id, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{24}", public_id)):
        raise DeviceError("seller_storefront_unavailable")
    index = ref(client, "storefront_ids", public_id).get(transaction=tx).to_dict() or {}
    if index.get("seller_id") != seller:
        raise DeviceError("seller_storefront_mismatch")
    return {"app": row["app"], "mac": row["mac"], "duration_days": duration_days, "plan_months": plan_months,
            "amount_cents": plan_cents, "currency": "BRL",
            "operation": "renewal" if row.get("license_kind") == "paid" else "activation",
            "payment_available": False}

def activation_quote(client, ident, key):
    """Authenticated read-only quote; never a payment or license mutation."""
    t = int(time.time())
    @firestore.transactional
    def read(tx):
        _, row = authenticated_device(client, tx, ident, key)
        return _activation_quote_in_transaction(client, tx, row, t)
    return read(client.transaction())

def issue_activation_portal_ticket(client, ident, key):
    """One-time browser handoff. Never transfer the long-lived device key."""
    t = int(time.time())
    ticket = secrets.token_urlsafe(32)
    ticket_ref = ref(client, "activation_portal_tickets", digest(ticket))
    @firestore.transactional
    def issue(tx):
        _, row = authenticated_device(client, tx, ident, key)
        _activation_quote_in_transaction(client, tx, row, t)
        # Only one outstanding ticket per installation; remove the old index.
        pointer = ref(client, "activation_portal_pending", ident)
        prior = pointer.get(transaction=tx).to_dict() or {}
        old_hash = prior.get("ticket_hash")
        if isinstance(old_hash, str) and re.fullmatch(r"[0-9a-f]{64}", old_hash):
            tx.delete(ref(client, "activation_portal_tickets", old_hash))
        tx.create(ticket_ref, {"installation_id": ident, "key_hash": row["key_hash"],
                              "seller_id": row["owner_id"], "expires_at": t + 300})
        tx.set(pointer, {"ticket_hash": digest(ticket), "expires_at": t + 300})
        return {"ticket": ticket, "expires_at": t + 300, "payment_available": False}
    return issue(client.transaction())

def _mac_browser_checkout_scope(client, tx=None, installation_id=None):
    """Allow the emulator or exactly one authorized synthetic hosted installation."""
    import os
    if os.environ.get("FIRESTORE_EMULATOR_HOST"):
        from firestore_wallet_simulation import _guard
        _guard(client)
        return None
    allowed=os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID","")
    if (os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_EVIDENCE_ENABLED")!="yes"
            or os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED")!="yes"
            or os.environ.get("IVEPLAY_PRIVATE_REGISTRATION_ONLY")!="yes"
            or os.environ.get("IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED")!="yes"
            or client.project!="iveplay"
            or getattr(client,"_database_string",None)!="projects/iveplay/databases/(default)"
            or not re.fullmatch(r"[a-f0-9]{32}",allowed)):
        raise DeviceError("Hosted MAC Sandbox unavailable")
    if tx is not None:
        if installation_id!=allowed:
            raise DeviceError("Hosted MAC Sandbox installation unavailable")
        marker=ref(client,"system","homologation_guard").get(transaction=tx).to_dict()
        if marker!={"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True}:
            raise DeviceError("Synthetic pilot required")
    return allowed

def redeem_activation_portal_ticket(client, ticket, *, stage_order=False, plan_months=12, checkout_session=False):
    """Consume the short-lived proof and recheck the current license and offer."""
    if not isinstance(ticket, str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}", ticket):
        raise DeviceError("Invalid portal ticket")
    t = int(time.time())
    if type(checkout_session) is not bool or (checkout_session and not stage_order):
        raise DeviceError("Invalid checkout session scope")
    if checkout_session:
        from asaas_mac_checkout import configuration
        _, checkout_customer = configuration()
        hosted_scope = _mac_browser_checkout_scope(client)
    session = secrets.token_urlsafe(32) if checkout_session else None
    ticket_hash = digest(ticket)
    ticket_ref = ref(client, "activation_portal_tickets", ticket_hash)
    @firestore.transactional
    def redeem(tx):
        proof = ticket_ref.get(transaction=tx).to_dict() or {}
        ident = proof.get("installation_id")
        if (not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident)
                or type(proof.get("expires_at")) is not int or proof["expires_at"] <= t):
            raise DeviceError("Invalid portal ticket")
        pointer = ref(client, "activation_portal_pending", ident)
        pending = pointer.get(transaction=tx).to_dict() or {}
        row = ref(client, "installations", ident).get(transaction=tx).to_dict() or {}
        if (pending.get("ticket_hash") != ticket_hash or not row
                or not isinstance(row.get("key_hash"), str)
                or not isinstance(proof.get("key_hash"), str)
                or not hmac.compare_digest(row["key_hash"], proof["key_hash"])
                or row.get("owner_id") != proof.get("seller_id")):
            raise DeviceError("Invalid portal ticket")
        scoped_session=checkout_session and (hosted_scope is None or ident==hosted_scope)
        if scoped_session:
            _mac_browser_checkout_scope(client,tx,ident)
        quote = _activation_quote_in_transaction(client, tx, row, t, plan_months)
        if stage_order:
            # A staged order is immutable and does not initiate a payment.
            # Serialize concurrent checkouts through a per-installation pointer.
            order_pointer = ref(client, "activation_order_pending", ident)
            pending_order = order_pointer.get(transaction=tx).to_dict() or {}
            old_id = pending_order.get("order_id")
            old_ref = None
            old = {}
            if isinstance(old_id, str) and re.fullmatch(r"[0-9a-f]{64}", old_id):
                old_ref = ref(client, "activation_checkout_orders", old_id)
                old = old_ref.get(transaction=tx).to_dict() or {}
                if old and (old.get("installation_id") != ident
                            or old.get("status") not in ("staged", "superseded", "sandbox_charge_bound")):
                    raise DeviceError("Existing order requires verification")
            binding = {"installation_id": ident, "seller_id": row["owner_id"],
                       "key_hash": row["key_hash"], "app": quote["app"],
                       "mac": quote["mac"], "amount_cents": quote["amount_cents"],
                       "currency": quote["currency"], "duration_days": quote["duration_days"],
                       "plan_months": quote["plan_months"],
                       "operation": quote["operation"], "license_expires_at": row.get("expires_at")}
            resumed = old.get("status") == "sandbox_charge_bound"
            if resumed:
                # Resume only the same scoped Sandbox charge; never create another.
                if (not scoped_session or any(old.get(k) != v for k,v in binding.items())
                        or old.get("access_granted") is not False or old.get("payment_available") is not False
                        or type(old.get("expires_at")) is not int):
                    raise DeviceError("Existing order requires verification")
                charge = ref(client,"private_asaas_mac_orders",old_id).get(transaction=tx).to_dict() or {}
                payment_id = charge.get("payment_id")
                if (not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id)
                        or charge.get("order_id") != old_id or charge.get("status") != "bound"
                        or charge.get("environment") != "sandbox" or charge.get("billing_type") != "PIX"
                        or charge.get("customer_id") != checkout_customer
                        or charge.get("external_reference") != "iveplay-mac-"+old_id
                        or any(charge.get(k) != v for k,v in binding.items())):
                    raise DeviceError("Existing order requires verification")
                payment_index = ref(client,"private_asaas_mac_payment_ids",payment_id).get(transaction=tx).to_dict() or {}
                if payment_index.get("order_id") != old_id:
                    raise DeviceError("Existing order requires verification")
                order_id, expiry = old_id, max(old["expires_at"],t+900)
                tx.update(old_ref, {"expires_at":expiry})
                tx.set(order_pointer, {"order_id":order_id,"expires_at":expiry})
            elif (old.get("status") == "staged" and type(old.get("expires_at")) is int
                    and old["expires_at"] > t and all(old.get(k) == v for k,v in binding.items())):
                order_id, expiry = old_id, old["expires_at"]
            else:
                order_id, expiry = digest("activation-order:"+ticket), t+1800
                if old_ref is not None and old.get("status") == "staged":
                    tx.update(old_ref, {"status": "superseded"})
                tx.create(ref(client, "activation_checkout_orders", order_id),
                          {**binding, "status":"staged", "created_at":t, "expires_at":expiry,
                           "payment_available":False, "access_granted":False})
                tx.set(order_pointer, {"order_id":order_id, "expires_at":expiry})
            quote = {**quote, "order_id":order_id, "order_expires_at":expiry, "order_status":"sandbox_charge_bound" if resumed else "staged"}
            if session is not None and scoped_session:
                # Replace prior browser proof for this order. Only a hash persists.
                tx.set(ref(client,"private_mac_checkout_sessions",order_id),
                       {"token_hash":digest(session),"installation_id":ident,
                        "seller_id":row["owner_id"],"key_hash":row["key_hash"],
                        "expires_at":min(expiry,t+900)})
                quote.update(checkout_token=session,checkout_token_expires_at=min(expiry,t+900))
                if hosted_scope is not None:
                    quote["sandbox_evidence_only"]=True
        tx.delete(ticket_ref)
        tx.delete(pointer)
        return quote
    return redeem(client.transaction())

def authenticated_checkout_session(client, tx, order_id, token, *, allow_fulfilled=False):
    """Restricted browser proof: never accepts or reveals a device key."""
    hosted_scope=_mac_browser_checkout_scope(client)
    if hosted_scope is not None and allow_fulfilled:
        raise DeviceError("Hosted MAC Sandbox cannot fulfill licenses")
    if (not isinstance(order_id,str) or not re.fullmatch(r"[a-f0-9]{64}",order_id)
            or not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token)):
        raise DeviceError("Invalid checkout proof")
    now=int(time.time())
    proof=ref(client,"private_mac_checkout_sessions",order_id).get(transaction=tx).to_dict() or {}
    ident=proof.get("installation_id")
    if (not isinstance(ident,str) or not re.fullmatch(r"[0-9a-f]{32}",ident)
            or type(proof.get("expires_at")) is not int or proof["expires_at"]<=now
            or not isinstance(proof.get("token_hash"),str)
            or not hmac.compare_digest(proof["token_hash"],digest(token))):
        raise DeviceError("Invalid checkout proof")
    _mac_browser_checkout_scope(client,tx,ident)
    order=ref(client,"activation_checkout_orders",order_id).get(transaction=tx).to_dict() or {}
    pointer=ref(client,"activation_order_pending",ident).get(transaction=tx).to_dict() or {}
    doc=ref(client,"installations",ident)
    row=doc.get(transaction=tx).to_dict() or {}
    fulfilled=allow_fulfilled is True and order.get("status")=="fulfilled_simulation"
    if (pointer.get("order_id")!=order_id or order.get("installation_id")!=ident
            or (not fulfilled and order.get("status") not in ("staged","sandbox_charge_reserved","sandbox_charge_bound"))
            or type(order.get("expires_at")) is not int or order["expires_at"]<=now
            or order.get("access_granted") is not False or order.get("payment_available") is not False
            or not isinstance(row.get("key_hash"),str)
            or not isinstance(proof.get("key_hash"),str)
            or not hmac.compare_digest(row["key_hash"],proof["key_hash"])
            or order.get("key_hash")!=row["key_hash"]
            or row.get("owner_id")!=proof.get("seller_id") or order.get("seller_id")!=proof.get("seller_id")
            or (order.get("simulated_expires_at") if fulfilled else order.get("license_expires_at"))!=row.get("expires_at")):
        raise DeviceError("Invalid checkout proof")
    quote=_activation_quote_in_transaction(client,tx,row,now,order.get("plan_months"))
    if any(order.get(k)!=quote[k] for k in ("app","mac","currency","amount_cents","duration_days","plan_months")) or (not fulfilled and order.get("operation")!=quote["operation"]):
        raise DeviceError("Invalid checkout proof")
    return ident,doc,row


def scoped_pilot_trial_status(client, ident, key, allowed_mac):
    """One explicitly approved synthetic installation; never a public trial grant."""
    if not isinstance(allowed_mac, str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", allowed_mac):
        raise DeviceError("Invalid pilot trial scope")
    t = int(time.time())
    @firestore.transactional
    def apply(tx):
        doc, row = authenticated_device(client, tx, ident, key)
        if row.get("license_kind") == "founder_permanent" or row.get("app") != "pro" or row.get("mac") != allowed_mac:
            return state(row, t)
        if row.get("blocked") or row.get("retired") or row.get("recovery_pending") or row.get("owner_id") is not None or row.get("trial_started_at") is not None or row.get("expires_at") is not None:
            return state(row, t)
        guard = ref(client, "system", "scoped_pro_trial_grant_v1")
        if guard.get(transaction=tx).exists:
            return state(row, t)
        update = {"trial_started_at":t, "expires_at":t+3*86400, "license_kind":"trial"}
        tx.create(guard, {"installation_id":ident, "started_at":t, "expires_at":update["expires_at"]})
        tx.update(doc, update)
        return state({**row, **update}, t)
    return apply(client.transaction())

def scoped_original_trial_status(client, ident, key, allowed_mac):
    """Explicit synthetic ORIGINAL recovery; preserve any existing trial deadline."""
    if not isinstance(allowed_mac,str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",allowed_mac):
        raise DeviceError("Invalid pilot trial scope")
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        doc,row=authenticated_device(client,tx,ident,key)
        if row.get("app") != "original" or row.get("mac") != allowed_mac:
            return state(row,t)
        if row.get("blocked") or row.get("retired") or row.get("recovery_pending") or row.get("owner_id") is not None or row.get("trial_started_at") is not None or row.get("expires_at") is not None:
            return state(row,t)
        marker=ref(client,"system","homologation_guard").get(transaction=tx).to_dict()
        if marker != {"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True}:
            raise DeviceError("Synthetic pilot required")
        guard=ref(client,"system","scoped_original_trial_grant_v1")
        if guard.get(transaction=tx).exists:
            return state(row,t)
        initial=ref(client,"system","clean_install_original_trial_v1")
        prior=initial.get(transaction=tx).to_dict()
        old_doc=None
        start=t
        expiry=t+3*86400
        if prior:
            old_doc=ref(client,"installations",prior["installation_id"])
            old=old_doc.get(transaction=tx).to_dict()
            if not old or old.get("app") != "original" or old.get("owner_id") is not None or old.get("license_kind") != "trial" or old.get("blocked") or old.get("retired") or old.get("recovery_pending") or old.get("trial_started_at") != prior.get("started_at") or old.get("expires_at") != prior.get("expires_at"):
                return state(row,t)
            start=prior["started_at"]
            expiry=prior["expires_at"]
            if expiry <= t:
                return state(row,t)
        # Keep the correlation index consistent with the explicitly authorized trial.
        # This index restricts repeat trials; it never authorizes recovery.
        hint_id=row.get("registration_hint_index_id")
        hint_doc=None
        if hint_id is not None:
            if not isinstance(hint_id,str) or not re.fullmatch(r"[0-9a-f]{64}",hint_id):
                raise DeviceError("Invalid registration index")
            hint_doc=ref(client,"registration_hint_index",hint_id)
            hint_row=hint_doc.get(transaction=tx).to_dict()
            if not hint_row or hint_row.get("app") != "original":
                raise DeviceError("Invalid registration index")
            if hint_row.get("trial_started_at") is not None and (hint_row.get("trial_started_at") != start or hint_row.get("trial_expires_at") != expiry):
                return state(row,t)
        update={"trial_started_at":start,"expires_at":expiry,"license_kind":"trial"}
        if hint_doc is not None:
            tx.update(hint_doc,{"trial_started_at":start,"trial_expires_at":expiry})
        tx.create(guard,{"installation_id":ident,"started_at":start,"expires_at":expiry})
        if old_doc is not None:
            tx.update(old_doc,{"blocked":True})
        else:
            tx.create(initial,{"installation_id":ident,"started_at":start,"expires_at":expiry})
        tx.update(doc,update)
        return state({**row,**update},t)
    return apply(client.transaction())


def trial(client,ident,key):
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        doc,row=authenticated_device(client,tx,ident,key)
        if row.get("license_kind") == "founder_permanent" or row.get("trial_restricted") is True or row.get("recovery_pending") is True or row.get("trial_started_at") is not None or row["blocked"] or (row.get("expires_at") or 0)>t:
            raise DeviceError("Trial unavailable")
        update={"trial_started_at":t,"expires_at":t+3*86400,"license_kind":"trial"}
        if row.get("owner_id"):
            from player_notices import record as notify_player
            notify_player(client,tx,row["owner_id"],"player_registered",ident,t,
                          row,update["expires_at"],attributed=True)
        tx.update(doc,update)
        return state({**row,**update},t)
    return apply(client.transaction())

def hosted_mac_pairing_scope(client, tx=None, installation_id=None):
    """Opt-in, single-installation pairing in the guarded synthetic database."""
    import os
    allowed=os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_INSTALLATION_ID","")
    if (os.environ.get("IVEPLAY_HOSTED_MAC_PAIRING_ENABLED")!="yes"
            or os.environ.get("FIRESTORE_EMULATOR_HOST")
            or client.project!="iveplay"
            or getattr(client,"_database_string",None)!="projects/iveplay/databases/(default)"
            or not re.fullmatch(r"[a-f0-9]{32}",allowed)):
        raise DeviceError("Hosted pairing unavailable")
    if installation_id is not None and installation_id!=allowed:
        raise DeviceError("Hosted pairing unavailable")
    if tx is not None:
        marker=ref(client,"system","homologation_guard").get(transaction=tx).to_dict()
        if marker!={"purpose":"iveplay-homologation","project":"iveplay","database":"(default)","synthetic_data_only":True}:
            raise DeviceError("Synthetic pilot required")
    return allowed


def claim_code(client,ident,key,*,hosted=False):
    t=int(time.time())
    code=secrets.token_urlsafe(18)
    @firestore.transactional
    def apply(tx):
        _,row=authenticated_device(client,tx,ident,key)
        if hosted:
            hosted_mac_pairing_scope(client,tx,ident)
            if row.get("retired") or row.get("archived_at") or row.get("license_kind")=="paid":
                raise DeviceError("Hosted pairing unavailable")
        if row.get("license_kind") == "founder_permanent" or row.get("recovery_pending") is True or row.get("owner_id") is not None or row["blocked"]:
            raise DeviceError("Pairing unavailable")
        tx.set(ref(client,"device_claim_codes",ident),{"code_hash":digest(code),"expires_at":t+600})
        return {"claim_code":code,"expires_at":t+600}
    return apply(client.transaction())

def claim(client,token,product,mac,code,*,hosted=False):
    if product not in APPS or not isinstance(mac,str) or not re.fullmatch(r"02(?::[0-9A-Fa-f]{2}){5}",mac) or not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{24}",code):
        raise DeviceError("Invalid pairing data")
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        if hosted and actor.get("role")!="super_admin":
            raise DeviceError("Founder authorization required")
        index=ref(client,"device_macs",digest(product+":"+mac.upper())).get(transaction=tx).to_dict()
        if not index:
            raise DeviceError("Unknown device")
        ident=index["id"]
        if hosted:
            hosted_mac_pairing_scope(client,tx,ident)
        doc=ref(client,"installations",ident)
        row=doc.get(transaction=tx).to_dict()
        pair=ref(client,"device_claim_codes",ident)
        proof=pair.get(transaction=tx).to_dict()
        if not row or row.get("license_kind") == "founder_permanent" or row.get("owner_id") is not None or row["blocked"] or not proof or proof.get("recovery_preview") is True or proof["expires_at"]<=t or not hmac.compare_digest(proof["code_hash"],digest(code)):
            raise DeviceError("Pairing denied")
        if hosted:
            if row.get("retired") or row.get("archived_at") or row.get("recovery_pending") or row.get("license_kind")=="paid":
                raise DeviceError("Hosted pairing unavailable")
            profile_ref=ref(client,"seller_profiles",actor_id)
            profile=profile_ref.get(transaction=tx).to_dict()
            if profile is None:
                public_id=secrets.token_urlsafe(18)
                index_ref=ref(client,"storefront_ids",public_id)
                if index_ref.get(transaction=tx).exists:
                    raise DeviceError("Storefront collision")
                tx.create(index_ref,{"seller_id":actor_id})
                tx.create(profile_ref,{"public_id":public_id,"display_name":"IVEPLAY - Homologacao",
                                       "annual_price_cents":2000,"enabled":True,"updated_at":t})
            else:
                public_id=profile.get("public_id")
                if not isinstance(public_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{24}",public_id) or profile.get("enabled") is not True:
                    raise DeviceError("Existing storefront requires review")
                if (ref(client,"storefront_ids",public_id).get(transaction=tx).to_dict() or {}).get("seller_id")!=actor_id:
                    raise DeviceError("Existing storefront requires review")
        tx.delete(pair)
        tx.update(doc,{"owner_id":actor_id})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"client.claim","target_id":ident,"created_at":t})
        return {"id":ident}
    return apply(client.transaction())

def set_blocked(client,token,ident,blocked):
    if type(blocked) is not bool or not isinstance(ident,str) or not re.fullmatch(r"[0-9a-f]{32}",ident):
        raise DeviceError("Invalid parameters")
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        doc=ref(client,"installations",ident)
        row=doc.get(transaction=tx).to_dict()
        if not row:
            raise DeviceError("Unknown device")
        if row.get("owner_id")!=actor_id:
            raise AuthError("Forbidden")
        if row.get("retired") or row.get("archived_at"):
            raise DeviceError("Retired or archived installation cannot be modified")
        tx.update(doc,{"blocked":blocked})
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"client.block" if blocked else "client.unblock","target_id":ident,"created_at":t})
        return {"ok":True}
    return apply(client.transaction())

def transfer_license(client,token,source_id,target_mac,code,*,seller_request_preview=False):
    """Move a license to a fresh, paired installation of the same application."""
    if not isinstance(source_id,str) or not re.fullmatch(r"[0-9a-f]{32}",source_id) or not isinstance(target_mac,str) or not re.fullmatch(r"02(?::[0-9A-Fa-f]{2}){5}",target_mac) or not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{24}",code):
        raise DeviceError("Invalid transfer parameters")
    if type(seller_request_preview) is not bool:
        raise DeviceError('Invalid transfer mode')
    if seller_request_preview:
        import os
        if not os.environ.get('FIRESTORE_EMULATOR_HOST') or not client.project.startswith('demo-'):
            raise DeviceError('Transfer preview unavailable')
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,_=session_actor(client,tx,token,t)
        source_doc=ref(client,"installations",source_id)
        source=source_doc.get(transaction=tx).to_dict()
        if not source or source.get("owner_id")!=actor_id:
            raise AuthError("Forbidden")
        # Founder authorization is device-bound and must never be transferred by a seller.
        if source.get("license_kind") == "founder_permanent":
            raise DeviceError("Founder license cannot be transferred")
        if source.get("retired") or source.get("archived_at") or source.get("blocked") or (source.get("expires_at") or 0)<=t:
            raise DeviceError("Source license unavailable")
        index=ref(client,"device_macs",digest(source["app"]+":"+target_mac.upper())).get(transaction=tx).to_dict()
        if not index or index["id"]==source_id:
            raise DeviceError("Invalid target")
        target_id=index["id"]
        target_doc=ref(client,"installations",target_id)
        target=target_doc.get(transaction=tx).to_dict()
        proof_doc=ref(client,"device_claim_codes",target_id)
        proof=proof_doc.get(transaction=tx).to_dict()
        if seller_request_preview:
            if not proof or proof.get("recovery_preview") is not True or proof.get("recovery_seller_id") != actor_id or proof.get("target_mac") != target_mac.upper() or proof.get("app") != source["app"] or not target or target.get("recovery_pending") is not True:
                raise DeviceError("Transfer request unavailable")
        elif (target and target.get("recovery_pending") is True) or (proof and proof.get("recovery_preview") is True):
            raise DeviceError("Target unavailable")
        if not target or target.get("license_kind") == "founder_permanent" or target.get("retired") or target.get("archived_at") or target["app"]!=source["app"] or target.get("owner_id") is not None or target.get("blocked") or target.get("trial_started_at") is not None or (target.get("expires_at") or 0)>t or not proof or proof["expires_at"]<=t or not hmac.compare_digest(proof["code_hash"],digest(code)):
            raise DeviceError("Target unavailable")
        source_contact_doc=ref(client,"client_contacts",source_id)
        target_contact_doc=ref(client,"client_contacts",target_id)
        source_contact=source_contact_doc.get(transaction=tx).to_dict()
        target_contact=target_contact_doc.get(transaction=tx).to_dict()
        if target_contact is not None or (source_contact is not None and source_contact.get("owner_id")!=actor_id):
            raise DeviceError("Contact ownership conflict")
        if source_contact is not None:
            tx.create(target_contact_doc,{**source_contact,"updated_at":t})
            tx.delete(source_contact_doc)
        expiry=source["expires_at"]
        tx.update(source_doc,{"expires_at":None,"blocked":True,"retired":True,"transferred_to":target_id,"transferred_expires_at":expiry,"trial_started_at":source.get("trial_started_at") or t,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":firestore.DELETE_FIELD})
        tx.update(target_doc,{"owner_id":actor_id,"expires_at":expiry,"trial_started_at":source.get("trial_started_at") or t,"license_kind":state(source,t)["license_kind"],"recovery_pending":False,"transferred_from":source_id})
        tx.delete(proof_doc)
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"client.license_transfer","target_id":target_id,"source_id":source_id,"created_at":t})
        return {"ok":True,"expires_at":expiry,"target_id":target_id}
    return apply(client.transaction())


def request_seller_recovery_preview(client, ident, key, seller_id):
    """Isolated emulator preview: an authenticated unused installation requests
    seller review. The opaque request reference is for internal panel use only;
    it does not establish physical device identity or authorize recovery.
    """
    import os
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
        raise DeviceError("Recovery preview unavailable")
    if not isinstance(seller_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",seller_id):
        raise DeviceError("Invalid seller")
    t=int(time.time())
    request_id=secrets.token_urlsafe(18)
    @firestore.transactional
    def apply(tx):
        doc,row=authenticated_device(client,tx,ident,key)
        if row.get("license_kind") == "founder_permanent":
            raise DeviceError("Recovery preview unavailable")
        seller=ref(client,"accounts",seller_id).get(transaction=tx).to_dict()
        if not seller or seller.get("status")!="active" or seller.get("role") not in ("super_admin","chef_master","ultra_master","master_revenda") or (seller.get("expires_at") is not None and seller["expires_at"]<=t):
            raise DeviceError("Recovery unavailable")
        if row.get("owner_id") is not None or row.get("blocked") or row.get("retired") or row.get("trial_started_at") is not None or row.get("expires_at") is not None:
            raise DeviceError("Recovery unavailable")
        proof=ref(client,"device_claim_codes",ident)
        existing=proof.get(transaction=tx).to_dict()
        if existing and existing.get("recovery_preview") is True and existing.get("expires_at",0)>t:
            if existing.get("recovery_seller_id")!=seller_id:
                raise DeviceError("Recovery already pending")
            return {"request_id":existing["request_ref"],"target_mac":row["mac"],"expires_at":existing["expires_at"]}
        # Do not overwrite a live ordinary pairing credential with a recovery request.
        if existing and existing.get("expires_at",0)>t:
            raise DeviceError("Pairing already pending")
        tx.set(proof,{"code_hash":digest(request_id),"expires_at":t+600,"recovery_seller_id":seller_id,"recovery_preview":True,"request_ref":request_id,"target_mac":row["mac"],"app":row["app"]})
        tx.update(doc,{"recovery_pending":True})
        return {"request_id":request_id,"target_mac":row["mac"],"expires_at":t+600}
    return apply(client.transaction())


def list_seller_recovery_preview(client, token):
    """Only the authenticated recipient can see pending preview requests.
    A request is not proof that a particular original customer owns the target.
    """
    import os
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
        raise DeviceError("Recovery preview unavailable")
    t=int(time.time())
    @firestore.transactional
    def read(tx):
        actor_id,_=session_actor(client,tx,token,t)
        result=[]
        query=client.collection("device_claim_codes").where("recovery_seller_id","==",actor_id).limit(100)
        for snap in query.stream(transaction=tx):
            proof=snap.to_dict()
            if proof.get("recovery_preview") is not True or proof.get("expires_at",0)<=t:
                continue
            request_ref=proof.get("request_ref")
            if not isinstance(request_ref,str) or not hmac.compare_digest(digest(request_ref),proof.get("code_hash","")):
                continue
            target=ref(client,"installations",snap.id).get(transaction=tx).to_dict()
            if not target or target.get("license_kind") == "founder_permanent" or target.get("owner_id") is not None or target.get("blocked") or target.get("retired") or target.get("trial_started_at") is not None or target.get("expires_at") is not None:
                continue
            if target.get("mac")!=proof.get("target_mac") or target.get("app")!=proof.get("app"):
                continue
            result.append({"request_id":request_ref,"target_mac":target["mac"],"app":target["app"],"expires_at":proof["expires_at"]})
        return result
    return read(client.transaction())


def recover_installation(client,token,source_id,target_mac,code,reactivation_months=None):
    """Authorized seller recovery preserving the original MAC and license history.

    The target must be an unused installation proven by its short-lived pairing
    code. Rotate its key onto the source atomically and retire the temporary MAC.
    This is not a public recovery endpoint or proof of physical device identity.
    """
    if not isinstance(source_id,str) or not re.fullmatch(r"[0-9a-f]{32}",source_id) or not isinstance(target_mac,str) or not re.fullmatch(r"02(?::[0-9A-Fa-f]{2}){5}",target_mac) or not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_-]{24}",code):
        raise DeviceError("Invalid recovery parameters")
    if reactivation_months is not None and (type(reactivation_months) is not int or not 1 <= reactivation_months <= 12):
        raise DeviceError("Invalid reactivation period")
    t=int(time.time())
    @firestore.transactional
    def apply(tx):
        actor_id,actor=session_actor(client,tx,token,t)
        source_doc=ref(client,"installations",source_id)
        source=source_doc.get(transaction=tx).to_dict()
        if not source or not (source.get("owner_id")==actor_id or (source.get("owner_id") is None and actor["role"]=="super_admin")):
            raise AuthError("Forbidden")
        if source.get("license_kind") == "founder_permanent" or source.get("blocked") or source.get("retired"):
            raise DeviceError("Source unavailable")
        product=source["app"]
        target_index=ref(client,"device_macs",digest(product+":"+target_mac.upper()))
        index=target_index.get(transaction=tx).to_dict()
        if not index or index["id"]==source_id:
            raise DeviceError("Invalid target")
        target_id=index["id"]
        target_doc=ref(client,"installations",target_id)
        target=target_doc.get(transaction=tx).to_dict()
        proof_doc=ref(client,"device_claim_codes",target_id)
        proof=proof_doc.get(transaction=tx).to_dict()
        if not target or target.get("license_kind") == "founder_permanent" or target.get("app")!=product or target.get("owner_id") is not None or target.get("blocked") or target.get("retired") or target.get("trial_started_at") is not None or target.get("expires_at") is not None or not proof or proof["expires_at"]<=t or not hmac.compare_digest(proof["code_hash"],digest(code)):
            raise DeviceError("Target unavailable")
        if proof.get("recovery_preview") is True:
            import os
            if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-") or proof.get("recovery_seller_id")!=actor_id:
                raise AuthError("Forbidden")
        old_key=ref(client,"device_keys",digest(product+":"+source["key_hash"]))
        new_key=ref(client,"device_keys",digest(product+":"+target["key_hash"]))
        old_index=old_key.get(transaction=tx).to_dict()
        new_index=new_key.get(transaction=tx).to_dict()
        if not old_index or old_index.get("id")!=source_id or old_index.get("revoked") or not new_index or new_index.get("id")!=target_id or new_index.get("revoked"):
            raise DeviceError("Invalid recovery index")
        # Never revive the former key or remove the original license history.
        tx.set(old_key,{"id":source_id,"revoked":True})
        tx.set(new_key,{"id":source_id})
        changes={"key_hash":target["key_hash"],"recovered_at":t,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":firestore.DELETE_FIELD}
        expiry=source.get("expires_at")
        if reactivation_months is not None:
            if state(source,t)["license_kind"] != "paid":
                raise DeviceError("Paid license required for reactivation")
            import calendar
            from datetime import datetime, timezone
            now=datetime.fromtimestamp(t,timezone.utc)
            month_index=now.month-1+reactivation_months
            year=now.year+month_index//12
            month=month_index%12+1
            selected=int(now.replace(year=year,month=month,day=min(now.day,calendar.monthrange(year,month)[1])).timestamp())
            expiry=max(expiry or 0,selected)
            changes.update(expires_at=expiry,license_kind="paid")
        tx.update(source_doc,changes)
        tx.update(target_doc,{"key_hash":digest(secrets.token_hex(32)),"blocked":True,"retired":True,"recovered_to":source_id,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":firestore.DELETE_FIELD})
        tx.delete(proof_doc)
        tx.delete(ref(client,"device_claim_codes",source_id))
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":actor_id,"action":"client.license_recovery","target_id":source_id,"temporary_id":target_id,"created_at":t,"reactivation_months":reactivation_months,"previous_expires_at":source.get("expires_at"),"expires_at":expiry})
        return {"id":source_id,"mac":source["mac"],"expires_at":expiry,"trial_used":source.get("trial_started_at") is not None}
    return apply(client.transaction())


def recovered_identity(client,ident,key):
    """Return an original identity only for the key bound by a completed recovery."""
    validate_key(key)
    if not isinstance(ident,str) or not re.fullmatch(r"[0-9a-f]{32}",ident):
        raise DeviceError("Invalid recovery identity")
    @firestore.transactional
    def apply(tx):
        temporary=ref(client,"installations",ident).get(transaction=tx).to_dict()
        if not temporary or temporary.get("retired") is not True or not temporary.get("recovered_to"):
            raise DeviceError("Recovery unavailable")
        original_id=temporary["recovered_to"]
        _,original=authenticated_device(client,tx,original_id,key)
        if original.get("blocked") or original.get("app")!=temporary.get("app"):
            raise DeviceError("Recovery unavailable")
        return {"id":original_id,"mac":original["mac"],"app":original["app"]}
    return apply(client.transaction())


def rotate_private_pilot_key(client,old_hash,new_hash,mac):
    """Operator-only rotation; call exclusively after private database preflight."""
    for value in (old_hash,new_hash):
        validate_key(value)
    if old_hash==new_hash or not isinstance(mac,str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",mac):
        raise DeviceError("Invalid pilot rotation")
    @firestore.transactional
    def apply(tx):
        old_ref=ref(client,"device_keys",digest("pro:"+old_hash))
        new_ref=ref(client,"device_keys",digest("pro:"+new_hash))
        old=old_ref.get(transaction=tx).to_dict()
        new=new_ref.get(transaction=tx).to_dict()
        index=ref(client,"device_macs",digest("pro:"+mac)).get(transaction=tx).to_dict()
        if not old or not index or old.get("id")!=index.get("id"):
            raise DeviceError("Pilot rotation identity mismatch")
        ident=index["id"]
        doc=ref(client,"installations",ident)
        row=doc.get(transaction=tx).to_dict()
        if not row or row.get("app")!="pro" or row.get("mac")!=mac or row.get("retired") or row.get("trial_started_at") is None:
            raise DeviceError("Pilot rotation source mismatch")
        if old.get("revoked") is True and new=={"id":ident} and row.get("key_hash")==new_hash:
            return
        if old.get("revoked") or new is not None or row.get("key_hash")!=old_hash:
            raise DeviceError("Pilot rotation collision")
        tx.set(old_ref,{"id":ident,"revoked":True})
        tx.create(new_ref,{"id":ident})
        tx.update(doc,{"key_hash":new_hash,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":firestore.DELETE_FIELD})
        tx.delete(ref(client,"device_claim_codes",ident))
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":"private_pilot_operator","action":"client.pilot_key_rotation","target_id":ident,"created_at":int(time.time())})
    return apply(client.transaction())


def verify_private_recovery_anchor(client, ident, initial_hash):
    """Read-only startup check for an operator-selected existing PRO identity."""
    if not isinstance(ident, str) or not re.fullmatch(r"[0-9a-f]{32}", ident):
        raise DeviceError("Invalid pilot recovery anchor")
    validate_key(initial_hash)
    @firestore.transactional
    def apply(tx):
        index = ref(client, "device_keys", digest("pro:"+initial_hash)).get(transaction=tx).to_dict()
        row = ref(client, "installations", ident).get(transaction=tx).to_dict()
        if not index or index.get("id") != ident or not row or row.get("app") != "pro" or row.get("retired") or row.get("blocked"):
            raise DeviceError("Invalid pilot recovery anchor")
        mac = row.get("mac")
        if not isinstance(mac, str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", mac):
            raise DeviceError("Invalid pilot recovery anchor")
        mac_index = ref(client, "device_macs", digest("pro:"+mac)).get(transaction=tx).to_dict()
        current_hash = row.get("key_hash")
        validate_key(current_hash)
        current_index = ref(client, "device_keys", digest("pro:"+current_hash)).get(transaction=tx).to_dict()
        if mac_index != {"id": ident} or current_index != {"id": ident}:
            raise DeviceError("Invalid pilot recovery anchor")
        if index != ({"id": ident} if current_hash == initial_hash else {"id": ident, "revoked": True}):
            raise DeviceError("Invalid pilot recovery anchor")
        return ident
    return apply(client.transaction())


def private_recovery_registration(client, ident, key):
    """Resolve an existing scoped PRO installation; never create a new one."""
    validate_key(key)
    @firestore.transactional
    def apply(tx):
        _, row = authenticated_device(client, tx, ident, key)
        if row.get("app") != "pro" or row.get("retired"):
            raise DeviceError("Recovery unavailable")
        index = ref(client, "device_keys", digest("pro:"+digest(key))).get(transaction=tx).to_dict()
        if index != {"id": ident}:
            raise DeviceError("Recovery unavailable")
        return {"id": ident, "mac": row["mac"], "attributed": row.get("owner_id") is not None}
    return apply(client.transaction())


def issue_recovery_secret(client,ident,key):
    """Generate a replacement recovery secret for the authenticated installation."""
    secret=secrets.token_urlsafe(32)
    @firestore.transactional
    def apply(tx):
        doc,row=authenticated_device(client,tx,ident,key)
        if row.get("blocked") or row.get("retired"):
            raise DeviceError("Recovery unavailable")
        tx.update(doc,{"recovery_secret_hash":digest("recovery:v1:"+secret),"last_recovery_hash":firestore.DELETE_FIELD})
        return {"recovery_code":secret}
    return apply(client.transaction())


def redeem_recovery_secret(client,product,mac,secret,new_key,*,expected_installation_id=None):
    """Recover before registration; no temporary license or additional trial."""
    validate_key(new_key)
    # Optional operator-selected scope, never supplied by an HTTP caller.
    if expected_installation_id is not None and (not isinstance(expected_installation_id,str) or not re.fullmatch(r"[0-9a-f]{32}",expected_installation_id)):
        raise DeviceError("Recovery unavailable")
    if product not in APPS or not isinstance(mac,str) or not re.fullmatch(r"02(?::[0-9A-Fa-f]{2}){5}",mac) or not isinstance(secret,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",secret):
        raise DeviceError("Recovery unavailable")
    new_hash=digest(new_key)
    proof_hash=digest("recovery:v1:"+secret)
    @firestore.transactional
    def apply(tx):
        index=ref(client,"device_macs",digest(product+":"+mac.upper())).get(transaction=tx).to_dict()
        if not index:
            raise DeviceError("Recovery unavailable")
        ident=index["id"]
        if expected_installation_id is not None and ident != expected_installation_id:
            raise DeviceError("Recovery unavailable")
        doc=ref(client,"installations",ident)
        row=doc.get(transaction=tx).to_dict()
        if not row or row.get("app")!=product or row.get("mac")!=mac.upper() or row.get("blocked") or row.get("retired"):
            raise DeviceError("Recovery unavailable")
        new_ref=ref(client,"device_keys",digest(product+":"+new_hash))
        new_index=new_ref.get(transaction=tx).to_dict()
        # Retry after a lost response is safe only for the already-bound key.
        if row.get("key_hash")==new_hash and new_index=={"id":ident} and hmac.compare_digest(row.get("last_recovery_hash",""),proof_hash):
            return {"id":ident,"mac":row["mac"],"app":product}
        if not hmac.compare_digest(row.get("recovery_secret_hash",""),proof_hash) or new_index is not None:
            raise DeviceError("Recovery unavailable")
        old_ref=ref(client,"device_keys",digest(product+":"+row["key_hash"]))
        old_index=old_ref.get(transaction=tx).to_dict()
        if old_index!={"id":ident}:
            raise DeviceError("Recovery unavailable")
        tx.set(old_ref,{"id":ident,"revoked":True})
        tx.create(new_ref,{"id":ident})
        tx.update(doc,{"key_hash":new_hash,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":proof_hash})
        tx.delete(ref(client,"device_claim_codes",ident))
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"client.self_recovery","target_id":ident,"created_at":int(time.time())})
        return {"id":ident,"mac":row["mac"],"app":product}
    return apply(client.transaction())


def bind_verified_list_subject(client,ident,key,provider,subject):
    """Internal trusted-provider adapter only; never accept an unverified client claim.

    Subject is an opaque provider-issued account identifier, not a playlist URL,
    username or password. Ambiguous bindings fail closed.
    """
    if not isinstance(provider,str) or not re.fullmatch(r"[a-z0-9_-]{1,64}",provider) or not isinstance(subject,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",subject):
        raise DeviceError("Invalid verified list identity")
    @firestore.transactional
    def apply(tx):
        doc,row=authenticated_device(client,tx,ident,key)
        if row.get("blocked") or row.get("retired") or not state(row,int(time.time()))["active"]:
            raise DeviceError("Binding unavailable")
        binding=ref(client,"verified_list_bindings",digest("v1:"+row["app"]+":"+provider+":"+subject))
        existing=binding.get(transaction=tx).to_dict()
        expected={"id":ident,"app":row["app"],"owner_id":row.get("owner_id")}
        if existing is not None and existing!=expected:
            raise DeviceError("Ambiguous list binding")
        if existing is None:
            tx.create(binding,expected)
        return {"ok":True}
    return apply(client.transaction())


def recover_verified_list_subject(client,product,provider,subject,new_key):
    """Internal adapter only, after fresh independent provider authorization.

    Never expose this function as an endpoint accepting a client-asserted
    subject. A trusted provider must prove the customer's recovery entitlement.
    """
    validate_key(new_key)
    if product not in APPS or not isinstance(provider,str) or not re.fullmatch(r"[a-z0-9_-]{1,64}",provider) or not isinstance(subject,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",subject):
        raise DeviceError("Recovery unavailable")
    new_hash=digest(new_key)
    @firestore.transactional
    def apply(tx):
        binding=ref(client,"verified_list_bindings",digest("v1:"+product+":"+provider+":"+subject)).get(transaction=tx).to_dict()
        if not binding or binding.get("app")!=product:
            raise DeviceError("Recovery unavailable")
        ident=binding["id"]
        doc=ref(client,"installations",ident)
        row=doc.get(transaction=tx).to_dict()
        if not row or row.get("app")!=product or row.get("owner_id")!=binding.get("owner_id") or row.get("blocked") or row.get("retired"):
            raise DeviceError("Recovery unavailable")
        new_ref=ref(client,"device_keys",digest(product+":"+new_hash))
        new_index=new_ref.get(transaction=tx).to_dict()
        if row.get("key_hash")==new_hash and new_index=={"id":ident}:
            return {"id":ident,"mac":row["mac"],"app":product}
        if new_index is not None:
            raise DeviceError("Recovery unavailable")
        old_ref=ref(client,"device_keys",digest(product+":"+row["key_hash"]))
        old_index=old_ref.get(transaction=tx).to_dict()
        mac_index=ref(client,"device_macs",digest(product+":"+row["mac"])).get(transaction=tx).to_dict()
        if old_index!={"id":ident} or mac_index!={"id":ident}:
            raise DeviceError("Recovery unavailable")
        tx.set(old_ref,{"id":ident,"revoked":True})
        tx.create(new_ref,{"id":ident})
        tx.update(doc,{"key_hash":new_hash,"recovery_secret_hash":firestore.DELETE_FIELD,"last_recovery_hash":firestore.DELETE_FIELD})
        tx.delete(ref(client,"device_claim_codes",ident))
        tx.create(ref(client,"audit_events",uuid.uuid4().hex),{"actor_id":ident,"action":"client.verified_provider_recovery","target_id":ident,"created_at":int(time.time())})
        return {"id":ident,"mac":row["mac"],"app":product}
    return apply(client.transaction())
