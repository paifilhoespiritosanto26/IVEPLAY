"""Pure supplier adapter contract; no network or production issuance."""
from dataclasses import dataclass, field
from typing import Protocol

@dataclass(frozen=True)
class TrialRequest:
    owner_id: str
    device_id: str
    app: str
    request_id: str

@dataclass(frozen=True)
class TrialResult:
    expires_at: int
    credentials: dict = field(repr=False)

class SupplierAdapter(Protocol):
    def issue_trial(self, request: TrialRequest) -> TrialResult: ...

def validate_result(result, now):
    if not isinstance(result, TrialResult):
        raise ValueError("Invalid supplier response")
    if type(result.expires_at) is not int or result.expires_at <= now:
        raise ValueError("Invalid supplier expiry")
    if not isinstance(result.credentials, dict) or not result.credentials:
        raise ValueError("Missing access details")
    if any(not isinstance(k, str) or not isinstance(v, str) or not v.strip()
           for k, v in result.credentials.items()):
        raise ValueError("Invalid access details")
    return result

def prepare_request(device, owner_id, supplier_owner_id, request_id, offer_enabled, supplier_validated):
    if not owner_id or device.get("owner_id") != owner_id or supplier_owner_id != owner_id:
        raise PermissionError("Supplier ownership mismatch")
    if device.get("blocked") is not False or offer_enabled is not True or supplier_validated is not True:
        raise PermissionError("Trial not permitted")
    if device.get("app") not in ("original", "pro", "premium", "ultra_hd"):
        raise ValueError("Unsupported app")
    if not all(isinstance(x, str) and x.strip() for x in (device.get("id"), request_id)):
        raise ValueError("Missing identity")
    return TrialRequest(owner_id, device["id"], device["app"], request_id)
