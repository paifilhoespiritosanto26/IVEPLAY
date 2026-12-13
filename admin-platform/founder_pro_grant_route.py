"""Private founder PRO grant route, staged only; NOT registered on production app.

Registration requires explicit operator opt-in and PANEL_RULES allowlisting
in the backend deployment branch after integration tests and review.
"""
import os
import re
from flask import jsonify, request
from firestore_founder_pro_grant import FounderGrantError, grant_founder_pro_license
from firestore_auth import AuthError


def register_founder_pro_grant_route(app, client):
    if os.environ.get("IVEPLAY_PRIVATE_FOUNDER_PRO_GRANT_ENABLED") != "yes":
        return False

    @app.post("/api/founder/pro/permanent-license")
    def founder_pro_permanent_license():
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer ") or not re.fullmatch(r"Bearer [A-Za-z0-9_-]{43}", header):
            return jsonify(error="Unauthorized"), 401
        # Bound input before JSON parsing; the endpoint accepts only two small fields.
        if request.content_length is None or request.content_length > 1024:
            return jsonify(error="Invalid request"), 400
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict) or set(payload) != {"installation_id", "expected_mac"}:
            return jsonify(error="Invalid request"), 400
        installation_id = payload["installation_id"]
        expected_mac = payload["expected_mac"]
        if not isinstance(installation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", installation_id):
            return jsonify(error="Invalid request"), 400
        if not isinstance(expected_mac, str) or not re.fullmatch(r"02(?::[0-9A-F]{2}){5}", expected_mac):
            return jsonify(error="Invalid request"), 400
        try:
            result = grant_founder_pro_license(
                client, header[7:], installation_id, expected_mac
            )
        except AuthError:
            return jsonify(error="Forbidden"), 403
        except FounderGrantError:
            return jsonify(error="Installation not eligible"), 409
        return jsonify(result), 200

    return True
