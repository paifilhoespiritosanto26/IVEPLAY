"""Offline request preparation for Asaas sandbox; no HTTP execution."""
import re
from dataclasses import dataclass
from wallet_payment_provider import PaymentsDisabled

SANDBOX_BASE = "https://api-sandbox.asaas.com/v3"

@dataclass(frozen=True)
class SandboxTransferLookup:
    provider_reference: str

    def __post_init__(self):
        if not isinstance(self.provider_reference, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", self.provider_reference):
            raise ValueError("Invalid transfer reference")

    def request_descriptor(self):
        return {"method": "GET", "url": SANDBOX_BASE + "/transfers/" + self.provider_reference,
                "headers": {"accept": "application/json", "User-Agent": "IVEPLAY-Sandbox/1.0"}}

class AsaasSandboxPreparation:
    def submit_payout(self, intent):
        raise PaymentsDisabled("Transfer submission not implemented")
    def lookup_payout(self, provider_reference):
        raise PaymentsDisabled("Sandbox transport not configured")
    def prepare_lookup(self, provider_reference):
        return SandboxTransferLookup(provider_reference).request_descriptor()

def prepare_authenticated_lookup(provider_reference, env=None):
    """Server-only request object; do not log headers. No network execution."""
    import os
    from urllib.request import Request
    settings = os.environ if env is None else env
    key = settings.get("IVEPLAY_ASAAS_SANDBOX_API_KEY", "")
    if not isinstance(key, str) or not re.fullmatch(r"\$aact_hmlg_[!-~]{1,512}", key):
        raise PaymentsDisabled("A valid sandbox key is required")
    descriptor = SandboxTransferLookup(provider_reference).request_descriptor()
    return Request(descriptor["url"], method="GET",
                   headers={**descriptor["headers"], "access_token":key})
