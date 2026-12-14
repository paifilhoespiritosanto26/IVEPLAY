"""Read-only verification of an existing commercial Asaas customer.

No customer creation, charge, personal data logging, or Sandbox fallback.
The expected tax identifier must come from an authorized operator and consent.
"""
import hmac
import os
import re
from mac_commercial_pix_transport import _request

class CustomerVerificationError(RuntimeError):
    pass

def normalize_tax_id(value):
    if not isinstance(value,str) or not re.fullmatch(r"[0-9./-]{11,18}",value):
        raise CustomerVerificationError("Invalid customer identity")
    digits=re.sub(r"[^0-9]","",value)
    if len(digits) not in (11,14) or len(set(digits))==1:
        raise CustomerVerificationError("Invalid customer identity")
    return digits

def verify_customer(customer_id,expected_tax_id):
    if (not isinstance(customer_id,str) or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer_id)
            or customer_id.startswith("cus_fixture_")):
        raise CustomerVerificationError("Invalid customer")
    expected=normalize_tax_id(expected_tax_id)
    key=os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_READ_KEY","").strip()
    if (os.environ.get("IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED")!="yes"
            or os.environ.get("IVEPLAY_COMMERCIAL_MAC_ENABLED")!="yes"
            or os.environ.get("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT")!="production"
            or os.environ.get("FIRESTORE_EMULATOR_HOST")
            or not key.startswith("$aact_prod_") or any(c.isspace() for c in key)):
        raise CustomerVerificationError("Customer verification disabled")
    row=_request("https://api.asaas.com/v3/customers/"+customer_id,key)
    if (not isinstance(row,dict) or row.get("id")!=customer_id
            or row.get("deleted") is not False
            or not hmac.compare_digest(normalize_tax_id(row.get("cpfCnpj")),expected)):
        raise CustomerVerificationError("Customer identity mismatch")
    # No CPF, name, address or email returned or stored.
    return customer_id
