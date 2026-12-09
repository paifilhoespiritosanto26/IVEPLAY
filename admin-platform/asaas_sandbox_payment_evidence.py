"""Internal Sandbox PIX payment evidence, isolated from commercial fulfillment."""
import os
import re
from asaas_payment_reconciliation import ReconciliationError, verify_received


def request_key(binding):
    reference = binding.get("external_reference")
    if not isinstance(reference,str) or not re.fullmatch(r"iveplay-sandbox-[a-f0-9]{32}",reference):
        raise ValueError("Invalid internal reference")
    return reference.removeprefix("iveplay-sandbox-")


def build_evidence(payment_id, binding, order):
    if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
        raise ValueError("Invalid payment")
    if not isinstance(binding,dict) or not isinstance(order,dict):
        raise ValueError("Missing order binding")
    request_id = request_key(binding)
    seller = binding.get("seller_id")
    customer = binding.get("customer_id")
    amount = binding.get("amount_cents")
    if (binding.get("environment")!="sandbox" or binding.get("purpose")!="panel_sale_test"
            or binding.get("billing_type")!="PIX"
            or not isinstance(seller,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",seller)
            or not isinstance(customer,str) or not re.fullmatch(r"cus_[A-Za-z0-9_-]{1,100}",customer)
            or type(amount) is not int or not 1<=amount<=10000
            or type(order.get("amount_cents")) is not int
            or order.get("status")!="bound" or order.get("payment_id")!=payment_id
            or any(order.get(k)!=binding.get(k) for k in ("seller_id","customer_id","amount_cents","external_reference","billing_type"))):
        raise ValueError("Internal order mismatch")
    return {"environment":"sandbox","purpose":"panel_sale_test","request_id":request_id,
            "payment_id":payment_id,"seller_id":seller,"customer_id":customer,
            "amount_cents":amount,"billing_type":"PIX","external_reference":binding["external_reference"],
            "access_granted":False,"wallet_credited":False}


def read_payment_status(client, *, seller_id, payment_id):
    if (os.environ.get("ASAAS_ENVIRONMENT")!="sandbox"
            or os.environ.get("IVEPLAY_ASAAS_RECONCILIATION")!="yes"
            or os.environ.get("IVEPLAY_ASAAS_TEST_PIX_ENABLED")!="yes"):
        raise ReconciliationError("Sandbox PIX disabled")
    if not isinstance(payment_id,str) or not re.fullmatch(r"pay_[A-Za-z0-9_-]{1,100}",payment_id):
        raise ValueError("Invalid payment")
    binding=client.collection("private_asaas_sandbox_bindings").document(payment_id).get().to_dict() or {}
    if binding.get("seller_id")!=seller_id:
        raise ValueError("Payment not owned")
    order=client.collection("private_asaas_test_charge_requests").document(request_key(binding)).get().to_dict() or {}
    expected=build_evidence(payment_id,binding,order)
    confirmed=verify_received(payment_id,expected_reference=expected["external_reference"],
                              expected_customer=expected["customer_id"],expected_cents=expected["amount_cents"],
                              expected_billing_type="PIX")
    record=client.collection("private_asaas_sandbox_payment_evidence").document(payment_id).get().to_dict()
    recorded=bool(record and all(record.get(k)==v for k,v in expected.items())
                  and type(record.get("verified_at")) is int and record["verified_at"]>0)
    return {"environment":"sandbox","payment_id":payment_id,"amount_cents":expected["amount_cents"],
            "provider_confirmed":confirmed,"webhook_recorded":recorded,
            "verified_at":record["verified_at"] if recorded else None,
            "access_granted":False,"wallet_credited":False}
