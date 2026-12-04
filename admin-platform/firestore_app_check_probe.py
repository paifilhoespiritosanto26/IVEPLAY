"""Opt-in diagnostic only; never creates installations or changes licenses."""
from flask import request, jsonify
from firestore_app_check import AppCheckDenied
from firestore_private_enrollment import enrolled_key, validate_enrollment_hash
from firestore_pilot_budget import PilotBudget


def attach_app_check_probe(app, *, enrollment_hash, verifier):
    enrollment_hash = validate_enrollment_hash(enrollment_hash)
    if not callable(verifier):
        raise RuntimeError("App Check verifier required")
    budget = PilotBudget()

    @app.post("/api/device/app-check-probe")
    def app_check_probe():
        authorization = request.headers.get("Authorization", "")
        if not authorization.startswith("Bearer ") or not enrolled_key(authorization[7:], enrollment_hash):
            return jsonify(error="Pilot enrollment required"), 403
        if not budget.reserve(12):
            return jsonify(error="Pilot admission limit reached"), 429
        try:
            if verifier(request.headers.get("X-Firebase-AppCheck")) is not True:
                raise AppCheckDenied("App verification rejected")
        except AppCheckDenied:
            return jsonify(error="App verification required"), 403
        return jsonify(ok=True, mode="app-check-probe"), 200
