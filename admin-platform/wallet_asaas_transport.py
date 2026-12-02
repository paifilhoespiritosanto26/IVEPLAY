"""Read-only sandbox transport. Not wired into the application or payout provider."""
import json
import os
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from wallet_asaas_sandbox import prepare_authenticated_lookup
from wallet_payment_provider import PaymentsDisabled

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Sandbox redirect refused")

def parse_transfer(raw, expected_reference):
    if not isinstance(raw, bytes) or len(raw) > 65536:
        raise ValueError("Invalid sandbox response size")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("id") != expected_reference:
        raise ValueError("Sandbox response reference mismatch")
    status = data.get("status")
    if not isinstance(status, str) or not status or len(status) > 64:
        raise ValueError("Invalid sandbox transfer status")
    # Raw status is informational only. Never settles a wallet.
    return {"reference": expected_reference, "provider_status": status, "mode": "sandbox"}

def lookup_sandbox_transfer(reference):
    if os.environ.get("IVEPLAY_ASAAS_SANDBOX_READ_ENABLED") != "true":
        raise PaymentsDisabled("Sandbox network access disabled")
    request = prepare_authenticated_lookup(reference)
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(request, timeout=10) as response:
            if response.status != 200:
                raise ValueError("Unexpected sandbox HTTP status")
            return parse_transfer(response.read(65537), reference)
    except Exception:
        # Do not expose provider payloads, URLs, credentials or headers.
        raise RuntimeError("Sandbox transfer lookup failed") from None
