"""Shared fail-closed configuration for the internal Sandbox checkout."""
import os
import re


def sandbox_checkout_config():
    method = os.environ.get("IVEPLAY_ASAAS_TEST_BILLING_TYPE", "BOLETO")
    customer = os.environ.get("IVEPLAY_ASAAS_TEST_CUSTOMER_ID", "")
    enabled = (os.environ.get("ASAAS_ENVIRONMENT") == "sandbox"
               and os.environ.get("IVEPLAY_ASAAS_TEST_CHARGE") == "yes"
               and os.environ.get("IVEPLAY_ASAAS_RECONCILIATION") == "yes"
               and os.environ.get("ASAAS_API_KEY", "").strip().startswith("$aact_hmlg_")
               and re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}", customer) is not None
               and method in ("BOLETO", "PIX")
               and (method != "PIX" or os.environ.get("IVEPLAY_ASAAS_TEST_PIX_ENABLED") == "yes"))
    return {"environment":"sandbox","billing_type":method if method in ("BOLETO","PIX") else None,
            "enabled":enabled,"amount_cents":500}
