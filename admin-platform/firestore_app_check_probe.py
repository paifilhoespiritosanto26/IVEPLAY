"""Opt-in diagnostic only; never creates installations or changes licenses."""
from flask import request, jsonify
from firestore_app_check import AppCheckDenied
from firestore_private_enrollment import enrolled_key, validate_enrollment_hash
from firestore_pilot_budget import PilotBudget


def attach_app_check_probe(app, *, enrollment_hash, verifier, persistent_budget=None):
    enrollment_hash = validate_enrollment_hash(enrollment_hash)
    if not callable(verifier):
        raise RuntimeError("App Check verifier required")
    budget = PilotBudget()

    @app.post("/api/device/app-check-probe")
    def app_check_probe():
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer ") or not enrolled_key(authorization[7:], enrollment_hash):
            return jsonify(error="Pilot enrollment required"), 403
        if not budget.reserve(12) or (persistent_budget is not None and not persistent_budget.reserve(12)):
            return jsonify(error="Pilot admission limit reached"), 429
        try:
            if verifier(request.headers.get("X-Firebase-AppCheck")) is not True:
                raise AppCheckDenied("App verification rejected")
        except AppCheckDenied:
            return jsonify(error="App verification required"), 403
        # Optional correlation diagnostic, not a device credential. Never store
        # or log the hint here; echo it only to the already authenticated pilot.
        import re
        data = request.get_json(silent=True)
        if data is not None:
            if not isinstance(data, dict) or set(data) != {"device_hint"} or not isinstance(data["device_hint"], str) or not re.fullmatch(r"[0-9a-f]{64}", data["device_hint"]):
                return jsonify(error="Invalid diagnostic request"), 400
            return jsonify(ok=True, mode="app-check-probe", device_hint=data["device_hint"]), 200
        return jsonify(ok=True, mode="app-check-probe"), 200


def attach_configured_private_probe(app, client):
    """Disabled by default; restricted to one existing private test key.

    Failure leaves the diagnostic unavailable and the existing private routes
    unchanged. No public enrollment is enabled here.
    """
    import os
    from firestore_persistent_pilot_budget import PersistentPilotBudget, reserve_block

    flag = os.environ.get("IVEPLAY_PRIVATE_APP_CHECK_PROBE", "no")
    if flag == "no":
        return False
    if flag != "yes" or os.environ.get("IVEPLAY_PRIVATE_PILOT_ENABLED") != "yes":
        raise RuntimeError("Explicit private diagnostic opt-in required")
    if client.project != "iveplay" or os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise RuntimeError("Unexpected diagnostic project")
    if os.environ.get("IVEPLAY_PRIVATE_PRO_RECOVERY_ENABLED", "no") != "no":
        raise RuntimeError("Diagnostic unavailable during scoped recovery")
    enrollment_hash = validate_enrollment_hash(os.environ.get("IVEPLAY_PRIVATE_APP_CHECK_PROBE_HASH"))
    if enrollment_hash not in (
        os.environ.get("IVEPLAY_PRIVATE_PRO_KEY_HASH"),
        os.environ.get("IVEPLAY_PRIVATE_PRO_SECOND_TEST_HASH"),
    ):
        raise RuntimeError("Diagnostic requires existing pilot enrollment")
    from firebase_admin import credentials, initialize_app, get_app
    from firestore_app_check import firebase_enrollment_verifier
    try:
        firebase_app = get_app("iveplay-app-check-probe")
    except ValueError:
        firebase_app = initialize_app(
            credentials.Certificate("/etc/secrets/firebase-service-account.json"),
            {"projectId": "iveplay"},
            name="iveplay-app-check-probe",
        )
    verifier = firebase_enrollment_verifier(firebase_app, "1:370715519704:android:31565b8029db5a335e05ad")
    attach_app_check_probe(
        app, enrollment_hash=enrollment_hash, verifier=verifier,
        persistent_budget=PersistentPilotBudget(lambda: reserve_block(client)),
    )
    return True
