"""Restricted device-only HTTP surface for homologation design.

Emulator by default; real private factory requires explicit preflight. No administrative,
payment, referral, or production startup routes are exposed.
"""
import os
from flask import Flask, request, jsonify
from panel_registry import customer_service
from google.cloud import firestore
import firestore_devices as devices
from firestore_streaming_offer import device_offer
from firestore_device_limit import reserve
from firestore_pilot_budget import PilotBudget
from firestore_persistent_pilot_budget import PersistentPilotBudget, reserve_block

from firestore_private_enrollment import validate_enrollment_hash, enrolled_key, enrolled_registration, scoped_request_shape

def create_device_app(client, *, persistent=False, enrollment_hash=None, recovery_installation_id=None, private_recovery_preview=False, app_check_verifier=None, automatic_trial=False):
    if not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"):
        raise RuntimeError("Disposable emulator required")
    if type(private_recovery_preview) is not bool or (private_recovery_preview and recovery_installation_id is None):
        raise RuntimeError("Explicit scoped private preview required")
    return _build_device_app(client, persistent=persistent, enrollment_hash=enrollment_hash, recovery_installation_id=recovery_installation_id, private=private_recovery_preview, app_check_verifier=app_check_verifier, automatic_trial=automatic_trial)


def create_private_device_app(client, *, hosted_catalog=False):
    from firestore_private_preflight import private_configuration, verify_private_database, private_recovery_anchor_configuration
    enrollment_hash = private_configuration()
    recovery_anchor = private_recovery_anchor_configuration()
    if hosted_catalog and (not all(os.environ.get(k) == "yes" for k in (
            "IVEPLAY_PANEL_MAC_PORTAL_ENABLED", "IVEPLAY_PANEL_DEVICE_API_ENABLED",
            "IVEPLAY_PRIVATE_REGISTRATION_ONLY", "IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION",
            "IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED"))
            or any(os.environ.get(k) for k in ("IVEPLAY_PRIVATE_SCOPED_TRIAL_MAC",
                                               "IVEPLAY_PRIVATE_ORIGINAL_TRIAL_MAC"))
            or os.environ.get("IVEPLAY_PRIVATE_CLEAN_INSTALL_TRIAL", "no") != "no"
            or os.environ.get("IVEPLAY_PRIVATE_CUSTOMER_TRIAL_PREVIEW", "no") != "no"):
        raise RuntimeError("Invalid hosted catalog scope")
    if hosted_catalog:
        verify_private_database(client, hosted_catalog=True)
    else:
        verify_private_database(client)
    trial_mac = os.environ.get("IVEPLAY_PRIVATE_SCOPED_TRIAL_MAC") or None
    original_trial_mac = os.environ.get("IVEPLAY_PRIVATE_ORIGINAL_TRIAL_MAC") or None
    clean_trial = os.environ.get('IVEPLAY_PRIVATE_CLEAN_INSTALL_TRIAL','no')
    repeat_trial = os.environ.get('IVEPLAY_PRIVATE_REPEAT_CLEAN_TRIAL','no')
    customer_preview = os.environ.get('IVEPLAY_PRIVATE_CUSTOMER_TRIAL_PREVIEW','no')
    customer_all = os.environ.get('IVEPLAY_PRIVATE_CUSTOMER_TRIAL_ALL_APPS','no')
    if customer_all not in ('yes','no') or (customer_all == 'yes' and customer_preview != 'yes'):
        raise RuntimeError('All-app customer preview requires explicit customer preview')
    if customer_preview not in ('yes','no') or (customer_preview == 'yes' and (os.environ.get('IVEPLAY_PRIVATE_REGISTRATION_ONLY') != 'yes' or os.environ.get('IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION') != 'yes' or trial_mac is not None)):
        raise RuntimeError('Invalid customer trial preview configuration')
    if repeat_trial not in ('yes','no') or (repeat_trial == 'yes' and clean_trial != 'yes'):
        raise RuntimeError('Invalid repeat clean trial configuration')
    if clean_trial not in ('yes','no') or (clean_trial == 'yes' and (trial_mac is not None or os.environ.get('IVEPLAY_PRIVATE_REGISTRATION_ONLY') != 'yes')):
        raise RuntimeError('Invalid clean installation trial scope')
    registration_mode = os.environ.get("IVEPLAY_PRIVATE_REGISTRATION_ONLY", "no")
    if (trial_mac is not None or original_trial_mac is not None) and registration_mode != "yes":
        raise RuntimeError("Scoped trial requires registration pilot")
    if registration_mode not in ("yes", "no"):
        raise RuntimeError("Invalid registration mode")
    if registration_mode == "yes":
        if recovery_anchor is not None or os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no") != "no":
            raise RuntimeError("Registration mode cannot be combined with recovery or rotation")
        from firebase_admin import credentials, initialize_app, get_app
        from firestore_app_check import firebase_enrollment_verifier
        try:
            firebase_app = get_app("iveplay-registration-only")
        except ValueError:
            firebase_app = initialize_app(
                credentials.Certificate("/etc/secrets/firebase-service-account.json"),
                {"projectId": "iveplay"}, name="iveplay-registration-only")
        app_ids = {"pro": "1:370715519704:android:31565b8029db5a335e05ad",
                   "original": "1:370715519704:android:09a9230e87260cbb5e05ad",
                   "premium": "1:370715519704:android:54a44ed465aceb3c5e05ad",
                   "ultra_hd": "1:370715519704:android:d3fa3dbf6565f91a5e05ad"}
        verifier = firebase_enrollment_verifier(firebase_app, app_ids["pro"])
        multi_app = os.environ.get("IVEPLAY_PRIVATE_MULTI_APP_REGISTRATION", "no")
        if multi_app not in ("yes", "no"):
            raise RuntimeError("Invalid multi-app registration mode")
        extra_verifiers = {product: firebase_enrollment_verifier(firebase_app, app_id)
                           for product, app_id in app_ids.items() if product != "pro"} if multi_app == "yes" else {}
        pilot_verifier = None
        if "original" in extra_verifiers and os.environ.get("IVEPLAY_ORIGINAL_PILOT_REGISTRATION") == "yes":
            pilot_verifier = firebase_enrollment_verifier(firebase_app, "1:370715519704:android:14a887e99d71d8955e05ad")
        return _build_device_app(client, persistent=True, enrollment_hash=None, private=True,
                                 app_check_verifier=verifier, extra_app_verifiers=extra_verifiers, original_pilot_verifier=pilot_verifier, original_trial_mac=original_trial_mac, registration_only=True, scoped_trial_mac=trial_mac, clean_install_pilot=clean_trial == 'yes', repeat_clean_pilot=repeat_trial == 'yes', customer_trial_preview=customer_preview == 'yes', customer_trial_all_apps=customer_all == 'yes')
    if recovery_anchor is not None:
        devices.verify_private_recovery_anchor(client, recovery_anchor, enrollment_hash)
        # Explicit single-installation pilot; no new registration or public enrollment.
        return _build_device_app(client, persistent=True, enrollment_hash=None, private=True, recovery_installation_id=recovery_anchor)
    rotation = os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_ENABLED", "no")
    if rotation not in ("yes", "no"):
        raise RuntimeError("Invalid rotation flag")
    if rotation == "yes":
        old_hash = validate_enrollment_hash(os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_FROM_HASH"))
        mac = os.environ.get("IVEPLAY_PRIVATE_PRO_ROTATE_MAC")
        devices.rotate_private_pilot_key(client, old_hash, enrollment_hash, mac)
    second_hash = os.environ.get("IVEPLAY_PRIVATE_PRO_SECOND_TEST_HASH")
    if second_hash:
        second_hash = validate_enrollment_hash(second_hash)
        if second_hash == enrollment_hash:
            raise RuntimeError("Second test identity must be distinct")
    return _build_device_app(client, persistent=True, enrollment_hash=enrollment_hash, private=True, second_enrollment_hash=second_hash)


def _build_device_app(client, *, persistent, enrollment_hash, private=False, recovery_installation_id=None, second_enrollment_hash=None, app_check_verifier=None, automatic_trial=False, registration_only=False, scoped_trial_mac=None, clean_install_pilot=False, repeat_clean_pilot=False, extra_app_verifiers=None, original_pilot_verifier=None, original_trial_mac=None, customer_trial_preview=False, customer_trial_all_apps=False):
    # Private scoped recovery requires persistent quota; real startup remains gated.
    if recovery_installation_id is not None:
        import re
        if (private and not persistent) or enrollment_hash is not None or not isinstance(recovery_installation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", recovery_installation_id):
            raise RuntimeError("Invalid recovery preview scope")
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 4096

    if enrollment_hash is not None:
        enrollment_hash = validate_enrollment_hash(enrollment_hash)
        if not persistent:
            raise RuntimeError("Restricted enrollment requires persistent budget")
    if second_enrollment_hash is not None:
        second_enrollment_hash = validate_enrollment_hash(second_enrollment_hash)
        if not private or not persistent or enrollment_hash is None or second_enrollment_hash == enrollment_hash:
            raise RuntimeError("Second test identity requires restricted private enrollment")
    if type(registration_only) is not bool or (registration_only and (not private or not persistent or enrollment_hash is not None or recovery_installation_id is not None or not callable(app_check_verifier) or automatic_trial)):
        raise RuntimeError("Invalid registration-only pilot")
    # This opt-in preview is deliberately limited to the disposable emulator unless explicitly gated.
    if app_check_verifier is not None and not registration_only and (private or enrollment_hash is not None or recovery_installation_id is not None or not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-") or not callable(app_check_verifier)):
        raise RuntimeError("App Check enrollment preview requires an isolated emulator")
    if type(automatic_trial) is not bool or (automatic_trial and (private or app_check_verifier is None or not os.environ.get("FIRESTORE_EMULATOR_HOST") or not client.project.startswith("demo-"))):
        raise RuntimeError("Automatic trial preview requires isolated verified enrollment")
    if original_trial_mac is not None:
        import re
        if not registration_only or "original" not in (extra_app_verifiers or {}) or not isinstance(original_trial_mac,str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}",original_trial_mac):
            raise RuntimeError("Invalid ORIGINAL trial scope")
    if scoped_trial_mac is not None:
        import re
        if not registration_only or not isinstance(scoped_trial_mac, str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", scoped_trial_mac):
            raise RuntimeError("Invalid scoped trial configuration")
    if type(clean_install_pilot) is not bool or (clean_install_pilot and (not registration_only or scoped_trial_mac is not None)):
        raise RuntimeError('Clean installation trial requires exclusive registration pilot')
    if type(repeat_clean_pilot) is not bool or (repeat_clean_pilot and not clean_install_pilot):
        raise RuntimeError('Repeat pilot requires clean install pilot')
    if type(customer_trial_preview) is not bool or (customer_trial_preview and (not private or not persistent or not registration_only or scoped_trial_mac is not None or not callable((extra_app_verifiers or {}).get('original')))):
        raise RuntimeError('Customer trial preview requires verified private ORIGINAL registration')
    if type(customer_trial_all_apps) is not bool or (customer_trial_all_apps and (not customer_trial_preview or not all(callable((extra_app_verifiers or {}).get(p)) for p in ('original','premium','ultra_hd')))):
        raise RuntimeError('All-app preview requires all app-specific verifiers')
    budget = PilotBudget()
    persistent_budget = PersistentPilotBudget(lambda: reserve_block(client)) if persistent else None
    costs = {"register": 12, "status": 2, "trial": 12, "claim_code": 8, "offer": 6, "recovery_identity": 4, "issue_recovery": 8, "redeem_recovery": 16, "private_identity": 4, "seller_recovery_request": 12, "activation_quote": 6, "activation_ticket": 10, "activation_ticket_redeem": 10}

    @app.before_request
    def admission():
        cost = costs.get(request.endpoint)
        if recovery_installation_id is not None and cost is not None:
            ident = (request.view_args or {}).get("ident")
            if ident is not None and ident != recovery_installation_id:
                return jsonify(error="Invalid operation"), 400
            if not scoped_request_shape("status" if request.endpoint == "private_identity" else request.endpoint, request.get_json(silent=True) if request.endpoint in ("register", "redeem_recovery") else None, request.headers.get("Authorization", "")):
                return jsonify(error="Invalid operation"), 400
        if registration_only and request.endpoint in ("trial", "claim_code", "recovery_identity", "issue_recovery", "redeem_recovery"):
            if request.endpoint!="claim_code":
                return jsonify(error="Activation requires seller authorization"), 403
            try:
                devices.hosted_mac_pairing_scope(client,installation_id=(request.view_args or {}).get("ident",""))
            except devices.DeviceError:
                return jsonify(error="Activation requires seller authorization"), 403
        if cost is not None and enrollment_hash is not None:
            if request.endpoint == "register":
                authorized = enrolled_registration(request.get_json(silent=True), enrollment_hash) or (second_enrollment_hash is not None and enrolled_registration(request.get_json(silent=True), second_enrollment_hash))
            else:
                header = request.headers.get("Authorization", "")
                authorized = header.startswith("Bearer ") and (enrolled_key(header[7:], enrollment_hash) or (second_enrollment_hash is not None and enrolled_key(header[7:], second_enrollment_hash)))
            if not authorized:
                return jsonify(error="Pilot enrollment required"), 403
        if cost is not None:
            limits = app.extensions.get("catalog_limits")
            if limits is not None:
                from firestore_catalog_limits import ROUTES
                if request.endpoint in ROUTES:
                    # Registration is admitted after Firebase verification below.
                    if request.endpoint == "register":
                        return None
                    ident = (request.view_args or {}).get("ident")
                    if ident is not None:
                        key()  # Check header shape before spending shared capacity.
                    return catalog_admission(limits, cost, ident)
            denial = None
            if not budget.reserve(cost):
                denial = "process_budget"
            elif persistent_budget is not None and not persistent_budget.reserve(cost):
                denial = "persistent_budget"
            if denial is not None:
                app.logger.warning("pilot admission denied: reason=%s endpoint=%s", denial, request.endpoint)
                response = jsonify(error="Pilot admission limit reached")
                response.headers["Retry-After"] = "60"
                return response, 429

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.errorhandler(devices.DeviceError)
    @app.errorhandler(ValueError)
    def invalid(_):
        return jsonify(error="Invalid operation"), 400

    def key():
        value = request.headers.get("Authorization", "")
        if not value.startswith("Bearer "):
            raise devices.DeviceError("Missing credentials")
        secret = value[7:]
        devices.validate_key(secret)
        return secret

    @app.get("/health")
    def health():
        return jsonify(ok=True, mode="homologation" if private else "device-emulator")

    def catalog_admission(limits, cost, ident=None):
        code, retry = limits.reserve(request.endpoint, cost, ident)
        if not code:
            return None
        app.logger.warning("catalog admission denied: code=%d endpoint=%s", code, request.endpoint)
        response = jsonify(error="Too many requests" if code == 429 else "Service temporarily unavailable")
        response.headers["Retry-After"] = str(retry)
        return response, code

    def limited(operation):
        allowed, retry = reserve(client, operation, request.remote_addr)
        if not allowed:
            app.logger.warning("pilot operation limit denied: operation=%s", operation)
            response = jsonify(error="Too many requests")
            response.headers["Retry-After"] = str(retry)
            return response, 429
        return None

    @app.post("/api/device/register")
    def register():
        data = request.get_json(silent=True)
        expected = {"app", "device_key", "device_hint"} if registration_only else {"app", "device_key"}
        if not isinstance(data, dict) or set(data) != expected:
            raise ValueError("Invalid registration")
        pilot = request.headers.get("X-IVEPLAY-Pilot")
        if pilot is not None and not (
            registration_only and pilot == "originalpilot" and data["app"] == "original"
            and callable(original_pilot_verifier) and callable(app_check_verifier)
        ):
            return jsonify(error="App verification required"), 403
        if app_check_verifier is not None:
            # Validate the application before creating a device or reserving a database mutation.
            from firestore_app_check import AppCheckDenied
            product = data["app"]
            verifier = app_check_verifier if product == "pro" else (extra_app_verifiers or {}).get(product) if isinstance(product, str) else None
            if pilot is not None:
                verifier = original_pilot_verifier
            if verifier is None:
                return jsonify(error="App verification required"), 403
            devices.validate_key(data["device_key"])
            try:
                if verifier(request.headers.get("X-Firebase-AppCheck")) is not True:
                    raise AppCheckDenied("App verification rejected")
            except AppCheckDenied:
                return jsonify(error="App verification required"), 403
        limits = app.extensions.get("catalog_limits")
        if limits is not None:
            denied = catalog_admission(limits, costs["register"])
            if denied is not None:
                return denied
        denied = limited("register")
        if denied is not None:
            return denied
        if recovery_installation_id is not None:
            if data["app"] != "pro":
                raise devices.DeviceError("Recovery unavailable")
            return jsonify(devices.private_recovery_registration(client, recovery_installation_id, data["device_key"])), 201
        if registration_only:
            options = {"registration_hint": data["device_hint"]}
            # Only the mounted catalog, after product-specific App Check and quota checks.
            # Dedicated recovery and limited previews keep their own admission rules.
            if (app.config.get("CATALOG_FIRST_TRIAL") is True and private and persistent
                    and app_check_verifier is not None and not customer_trial_preview
                    and not clean_install_pilot and not scoped_trial_mac and not original_trial_mac):
                return jsonify(devices.register(client, data["app"], data["device_key"],
                                                catalog_trial=True, **options)), 201
            if pilot is not None:
                # Outside the catalog the parallel APK only enrolls.
                return jsonify(devices.register(client, data["app"], data["device_key"], **options)), 201
            if customer_trial_preview and (data["app"] == "original" or customer_trial_all_apps):
                options["customer_trial_preview"] = True
            elif clean_install_pilot and (data["app"] == "pro" or data["app"] in (extra_app_verifiers or {})):
                options["clean_install_pilot"] = True
                if repeat_clean_pilot and data["app"] == "pro":
                    options["repeat_clean_pilot"] = True
            return jsonify(devices.register(client, data["app"], data["device_key"], **options)), 201
        return jsonify(devices.register(client, data["app"], data["device_key"], automatic_trial=automatic_trial)), 201

    if private and recovery_installation_id is not None:
        @app.get("/api/device/private-identity")
        def private_identity():
            # Existing scoped installation only; no enrollment or license mutation.
            return jsonify(devices.private_recovery_registration(client, recovery_installation_id, key()))

    def read_status(ident, secret):
        try:
            return devices.status(client, ident, secret)
        except devices.MissingInstallation:
            reader = app.extensions.get("commercial_only_status")
            if not reader or not customer_service():
                raise
            return reader(ident, secret)

    @app.get("/api/device/<ident>")
    def status(ident):
        secret = key()
        try:
            if scoped_trial_mac is not None:
                return jsonify(devices.scoped_pilot_trial_status(client, ident, secret, scoped_trial_mac))
            if original_trial_mac is not None:
                return jsonify(devices.scoped_original_trial_status(client, ident, secret, original_trial_mac))
            local = read_status(ident, secret)
            if (app.config.get("CATALOG_FIRST_TRIAL") is True and private and persistent
                    and registration_only and app_check_verifier is not None
                    and not customer_trial_preview and not clean_install_pilot):
                resolve = app.extensions.get("iveplay_catalog_status")
                if resolve:
                    local = resolve(ident, secret, local)
            return jsonify(local)
        except devices.DeviceError:
            if (not customer_service() and private and scoped_trial_mac is None and original_trial_mac is None
                    and os.environ.get("IVEPLAY_PREMIUM_TRIAL_RECOVERY_MODE") == "preview"
                    and ident == os.environ.get("IVEPLAY_PREMIUM_PILOT_INSTALLATION_ID")):
                try:
                    import time
                    until = os.environ.get("IVEPLAY_PREMIUM_TRIAL_RECOVERY_UNTIL", "")
                    if (len(until) == 10 and until.isascii() and until.isdecimal()
                            and 0 < int(until) - int(time.time()) <= 900):
                        from premium_trial_recovery import preview
                        outcome = preview(client, ident, secret)
                        app.logger.warning("premium_trial_preview=%s", outcome)
                        # Temporary read-only status for the authenticated pilot only.
                        if (outcome == "prospective_founder_checked"
                                and os.environ.get("IVEPLAY_PREMIUM_PENDING_STATUS_ENABLED") == "yes"):
                            import premium_trial_recovery
                            return jsonify(premium_trial_recovery.pending_status(client, ident, secret))
                except Exception:
                    # Keep the standard denial and never log credential-bearing errors.
                    app.logger.warning("premium_trial_preview=unavailable")
            if not customer_service() and private and os.environ.get("IVEPLAY_PREMIUM_INDEX_CHECK_ENABLED") == "yes":
                try:
                    from premium_index_check import observe_premium_status_failure
                    observe_premium_status_failure(client, ident, secret, app.logger)
                except Exception:
                    # Never log credential-bearing exceptions or replace the original rejection.
                    app.logger.warning("premium_index_check=unavailable")
            raise

    # The quote does not mutate licenses and never accepts a seller or price
    # supplied by the caller. Hosted availability requires a separate opt-in.
    mac_checkout_enabled = (not private and recovery_installation_id is None and enrollment_hash is None
            or private and registration_only and os.environ.get("IVEPLAY_PRIVATE_MAC_QUOTE_ENABLED") == "yes")
    sandbox_browser_enabled = (mac_checkout_enabled and not private
        and bool(os.environ.get("FIRESTORE_EMULATOR_HOST")) and client.project.startswith("demo-")
        and os.environ.get("IVEPLAY_MAC_SANDBOX_BROWSER_ENABLED")=="yes")
    hosted_mac_evidence = False
    if (not customer_service() and mac_checkout_enabled and private and persistent and registration_only
            and os.environ.get("IVEPLAY_HOSTED_MAC_SANDBOX_EVIDENCE_ENABLED")=="yes"):
        from asaas_mac_checkout import configuration
        from asaas_payment_reconciliation import ReconciliationError
        try:
            devices._mac_browser_checkout_scope(client)
            configuration()
            hosted_mac_evidence=True
        except (devices.DeviceError,ReconciliationError):
            app.logger.warning("Hosted MAC Sandbox evidence unavailable; existing device routes preserved")
    if sandbox_browser_enabled or hosted_mac_evidence:
        from asaas_mac_checkout import configuration
        configuration()
        costs.update({"mac_sandbox_create":20,"mac_sandbox_qr":12,"mac_sandbox_status":10,"mac_sandbox_complete":20})
    if mac_checkout_enabled:
        @app.get("/api/device/<ident>/activation-quote")
        def activation_quote(ident):
            secret = key()
            denied = limited("quote")
            if denied is not None:
                return denied
            return jsonify(devices.activation_quote(client, ident, secret))

        @app.post("/api/device/<ident>/activation-ticket")
        def activation_ticket(ident):
            secret = key()
            if request.get_json(silent=True) != {}:
                raise ValueError("Invalid request")
            denied = limited("quote")
            if denied is not None:
                return denied
            try:
                result = devices.issue_activation_portal_ticket(client, ident, secret)
            except devices.DeviceError as exc:
                # Expose only fixed business-state codes after device authentication.
                code = str(exc)
                if code in {"seller_not_linked", "seller_account_unavailable",
                            "seller_storefront_unavailable", "seller_storefront_mismatch",
                            "founder_license_not_for_sale"}:
                    app.logger.warning("activation_ticket_denied reason=%s", code)
                    return jsonify(error="Activation unavailable", code=code), 400
                raise
            ticket = result.pop("ticket")
            return jsonify(**result, portal_path="/activation-checkout#" + ticket), 201

        @app.post("/api/activation-checkout/quote")
        def activation_ticket_redeem():
            data = request.get_json(silent=True)
            if not isinstance(data, dict) or set(data) not in ({"ticket"}, {"ticket","plan_months"}):
                raise ValueError("Invalid ticket")
            denied = limited("quote")
            if denied is not None:
                return denied
            options={"stage_order":True,"plan_months":data.get("plan_months",12)}
            if sandbox_browser_enabled or hosted_mac_evidence:
                options["checkout_session"]=True
            try:
                result = devices.redeem_activation_portal_ticket(client, data["ticket"], **options)
            except (devices.DeviceError, ValueError, RuntimeError) as exc:
                # Never log the browser ticket, MAC, payment ID or raw exception.
                reasons = {
                    "Invalid portal ticket": "ticket_invalid_or_superseded",
                    "Existing order requires verification": "existing_order_requires_reconciliation",
                    "MAC Sandbox checkout disabled": "sandbox_configuration_unavailable",
                    "Hosted MAC Sandbox unavailable": "sandbox_scope_unavailable",
                    "Hosted MAC Sandbox installation unavailable": "sandbox_installation_outside_scope",
                    "Synthetic pilot required": "sandbox_guard_unavailable",
                    "Invalid MAC plan": "invalid_plan",
                    "seller_not_linked": "seller_not_linked",
                    "seller_account_unavailable": "seller_account_unavailable",
                    "seller_storefront_unavailable": "seller_storefront_unavailable",
                    "seller_storefront_mismatch": "seller_storefront_mismatch",
                    "founder_license_not_for_sale": "founder_license_not_for_sale",
                }
                app.logger.warning("activation_quote_denied reason=%s",
                                   reasons.get(str(exc), "other_validation"))
                raise
            return jsonify(result)

        if sandbox_browser_enabled or hosted_mac_evidence:
            from asaas_payment_reconciliation import ReconciliationError
            from asaas_mac_checkout import create_mac_sandbox_charge, complete_browser_mac_sandbox_order, record_mac_sandbox_receipt
            from firestore_activation import ActivationError
            from asaas_sandbox_pix_qr import get_mac_sandbox_pix_qr, get_mac_sandbox_payment_status

            def sandbox_browser_call(fn):
                denied=limited("quote")
                if denied is not None:
                    return denied
                data=request.get_json(silent=True)
                header=request.headers.get("Authorization","")
                if not isinstance(data,dict) or set(data)!={"order_id"} or not header.startswith("Bearer ") or len(header)!=50:
                    raise ValueError("Invalid checkout request")
                try:
                    return jsonify(fn(client,order_id=data["order_id"],checkout_token=header[7:]))
                except (ReconciliationError,ActivationError):
                    return jsonify(error="Sandbox payment requires verification"),409

            @app.post("/api/activation-checkout/sandbox-charge")
            def mac_sandbox_create():
                return sandbox_browser_call(create_mac_sandbox_charge)

            @app.post("/api/activation-checkout/sandbox-qr")
            def mac_sandbox_qr():
                return sandbox_browser_call(get_mac_sandbox_pix_qr)

            @app.post("/api/activation-checkout/sandbox-status")
            def mac_sandbox_status():
                return sandbox_browser_call(get_mac_sandbox_payment_status)

            @app.post("/api/activation-checkout/sandbox-complete")
            def mac_sandbox_complete():
                if hosted_mac_evidence:
                    def receipt_only(client, *, order_id, checkout_token):
                        result=record_mac_sandbox_receipt(client,order_id=order_id,checkout_token=checkout_token)
                        return {**result,"status":"verified_sandbox_evidence","real_funds_moved":False,
                                "simulated_wallet_completed":False}
                    return sandbox_browser_call(receipt_only)
                return sandbox_browser_call(complete_browser_mac_sandbox_order)

        @app.get("/activation-checkout")
        def activation_checkout():
            from flask import send_from_directory
            from pathlib import Path
            response = send_from_directory(Path(__file__).resolve().parent / "static", "activation-checkout.html")
            response.headers["Content-Security-Policy"] = "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'" + ("; img-src data:" if sandbox_browser_enabled or hosted_mac_evidence else "")
            return response

        @app.get("/activation-checkout.js")
        def activation_checkout_script():
            from flask import send_from_directory
            from pathlib import Path
            return send_from_directory(Path(__file__).resolve().parent / "static", "activation-checkout.js", mimetype="application/javascript")

    @app.post("/api/device/<ident>/trial")
    def trial(ident):
        secret = key()
        denied = limited("trial")
        if denied is not None:
            return denied
        return jsonify(devices.trial(client, ident, secret))

    @app.post("/api/device/<ident>/claim-code")
    def claim_code(ident):
        secret = key()
        denied = limited("pair")
        if denied is not None:
            return denied
        return jsonify(devices.claim_code(client, ident, secret, hosted=registration_only))

    # Exercise the same seller request contract on the isolated device surface.
    # Never expose the emulator-only operation in a private hosted deployment.
    if not private and enrollment_hash is None and recovery_installation_id is None and os.environ.get("FIRESTORE_EMULATOR_HOST") and client.project.startswith("demo-"):
        @app.post("/api/device/<ident>/recovery-request-preview")
        def seller_recovery_request(ident):
            data = request.get_json(silent=True)
            if not isinstance(data, dict) or set(data) != {"seller_id"}:
                raise ValueError("Invalid recovery request")
            secret = key()
            denied = limited("pair")
            if denied is not None:
                return denied
            return jsonify(devices.request_seller_recovery_preview(client, ident, secret, data["seller_id"])), 201

    @app.get("/api/device/<ident>/recovery-identity")
    def recovery_identity(ident):
        return jsonify(devices.recovered_identity(client, ident, key()))

    # Private scoped routes are exercised only through the emulator preview.
    # The real private startup gate remains closed.
    if not registration_only and enrollment_hash is None and (not private or recovery_installation_id is not None):
        @app.post("/api/device/<ident>/recovery-code")
        def issue_recovery(ident):
            secret = key()
            if recovery_installation_id is not None and ident != recovery_installation_id:
                raise devices.DeviceError("Recovery unavailable")
            denied = limited("pair")
            if denied is not None:
                return denied
            return jsonify(devices.issue_recovery_secret(client, ident, secret))

        @app.post("/api/device/recover")
        def redeem_recovery():
            secret = key()
            data = request.get_json(silent=True)
            if not isinstance(data, dict) or set(data) != {"app", "mac", "recovery_code"}:
                raise ValueError("Invalid recovery request")
            denied = limited("register")
            if denied is not None:
                return denied
            return jsonify(devices.redeem_recovery_secret(client, data["app"], data["mac"], data["recovery_code"], secret, expected_installation_id=recovery_installation_id))

    @app.get("/api/device/<ident>/streaming-offer")
    def offer(ident):
        if private:
            # No seller hierarchy traversal or payment offers in the first pilot.
            read_status(ident, key())
            return jsonify(enabled=False, trial_available=False, subscription_available=False)
        return jsonify(device_offer(client, ident, key()))

    @app.get("/activation-preview/assets/<asset>")
    def activation_preview_asset(asset):
        # Serve only the two approved, bundled public branding files.
        from flask import send_from_directory
        from pathlib import Path
        files = {"logo.png": "logos/ativacao.png", "background.png": "backgrounds/ativacao_fundo.png"}
        if not private or asset not in files:
            return "", 404
        return send_from_directory(Path(__file__).resolve().parent / "static", files[asset], mimetype="image/png")

    @app.get("/activation-preview")
    def activation_preview():
        # Static, read-only preview. No device lookup, credentials or payments.
        if not private:
            return "", 404
        if (os.environ.get("IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED") == "yes"
                and os.environ.get("IVEPLAY_PRIVATE_PAID_VISUAL_PORTAL_ENABLED") == "yes"
                and not (os.environ.get("IVEPLAY_PANEL_MAC_PORTAL_ENABLED") == "yes"
                         and os.environ.get("IVEPLAY_PANEL_DEVICE_API_ENABLED") == "yes")):
            from flask import redirect
            response = redirect("https://iveplay-painel-homologacao.onrender.com/activation-visual", code=302)
            return response
        return """<!doctype html><html lang="pt-BR"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>IVEPLAY | Portal de homologação</title>
<style>
:root{color-scheme:dark}*{box-sizing:border-box}
body{margin:0;background:#08090c;color:#f7f2ec;font:16px system-ui,sans-serif;min-height:100vh}
body::before{content:"";position:fixed;inset:0;background:linear-gradient(rgba(8,9,12,.68),rgba(8,9,12,.88)),url('/activation-preview/assets/background.png') center/cover no-repeat;z-index:-1}
main{max-width:760px;margin:auto;padding:28px 18px}
header{text-align:center;padding:8px 0 18px}header img{display:block;width:min(200px,70%);height:clamp(84px,24vw,150px);object-fit:contain;margin:0 auto 12px}h1,h2{color:#ffad4b;margin:12px 0}h1{font-size:clamp(25px,5vw,36px)}
section{background:rgba(25,20,17,.96);border:1px solid #a75b22;border-radius:16px;padding:22px;margin:16px 0}
p{line-height:1.6}small,footer{color:#c7bbb0}footer{text-align:center;padding:18px}
.status{border:1px solid #a75b22;border-radius:8px;padding:8px 12px;display:inline-block;color:#ffd29a;background:#332014}
</style></head><body><main><header>
<img src="/activation-preview/assets/logo.png" alt="IVEPLAY ATIVAÇÃO">
<h1>Portal de ativação IVEPLAY</h1><small>CHEF FUNDADOR • Ambiente de teste</small></header>
<section><h2>Ativação por MAC</h2><span class="status">Homologação</span>
<p>A consulta de licença permanece disponível no aplicativo.</p>
<p>A ativação anual e a renovação pelo portal ainda não estão disponíveis.</p></section>
<section><h2>Pagamento e suporte</h2><p>Nesta etapa não são realizadas cobranças, ativações, alterações de cadastro ou coleta de credenciais.</p></section>
<footer>IVEPLAY • Central de aplicativos</footer>
</main></body></html>""", 200, {"Content-Security-Policy": "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}

    @app.get("/api/device/portal-config")
    def portal():
        # Explicit opt-in, fixed HTTPS preview only; never advertise a payment URL.
        preview_enabled = private and os.environ.get("IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED") == "yes"
        portal_url = "https://iveplay-activation-homologacao.onrender.com/activation-preview" if preview_enabled else ""
        if (preview_enabled and os.environ.get("IVEPLAY_PANEL_MAC_PORTAL_ENABLED") == "yes"
                and os.environ.get("IVEPLAY_PANEL_DEVICE_API_ENABLED") == "yes"):
            portal_url = "https://iveplay-painel-homologacao.onrender.com/activation-preview"
        elif preview_enabled and os.environ.get("IVEPLAY_PRIVATE_PAID_VISUAL_PORTAL_ENABLED") == "yes":
            portal_url = "https://iveplay-painel-homologacao.onrender.com/activation-visual"
        if customer_service():
            portal_url = "https://iveplay-painel-homologacao.onrender.com/commercial-activation"
        return jsonify(portal_url=portal_url, customer_trial_preview_enabled=customer_trial_preview, customer_trial_preview_apps=(sorted(devices.APPS) if customer_trial_all_apps else ['original']) if customer_trial_preview else [], automatic_app_trial_enabled=automatic_trial, app_check_probe_enabled=private and "app_check_probe" in app.view_functions, app_check_registration_required=app_check_verifier is not None, restricted_enrollment_enabled=private and enrollment_hash is not None, automatic_registration_enabled=registration_only or (not private and enrollment_hash is None and recovery_installation_id is None), registration_only_enabled=registration_only, private_identity_enabled=private and recovery_installation_id is not None, customer_recovery_enabled=not registration_only and enrollment_hash is None and (not private or recovery_installation_id is not None))

    return app


def emulator_app():
    host = os.environ.get("FIRESTORE_EMULATOR_HOST")
    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "demo-iveplay")
    if not host or not project.startswith("demo-"):
        raise RuntimeError("Disposable emulator required")
    return create_device_app(firestore.Client(project=project))
