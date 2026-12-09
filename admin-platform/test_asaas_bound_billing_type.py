import unittest
from unittest.mock import Mock, patch
from asaas_sandbox_event_processor import reconcile_event


class BoundBillingTypeTests(unittest.TestCase):
    def setUp(self):
        self.db = Mock()
        self.event_ref = Mock()
        self.binding_ref = Mock()
        self.event_ref.get.return_value.to_dict.return_value = {
            "environment":"sandbox","event":"PAYMENT_RECEIVED",
            "status":"pending_verification","payment_id":"pay_test"}
        self.binding = {"environment":"sandbox","purpose":"panel_sale_test",
                        "seller_id":"seller","external_reference":"order-test",
                        "customer_id":"cus_test","amount_cents":500,"billing_type":"PIX"}
        self.binding_ref.get.return_value.to_dict.return_value = self.binding
        refs = {"asaas_sandbox_inbox":self.event_ref,
                "private_asaas_sandbox_bindings":self.binding_ref}
        def collection(name):
            col = Mock()
            col.document.return_value = refs[name]
            return col
        self.db.collection.side_effect = collection

    def test_bound_method_passed_to_provider_and_mismatch_denied(self):
        with patch.dict("os.environ", {"ASAAS_ENVIRONMENT":"sandbox",
                        "IVEPLAY_ASAAS_RECONCILIATION":"yes"}, clear=True), patch(
                        "asaas_sandbox_event_processor.verify_received", return_value=False) as verify:
            self.assertEqual(reconcile_event(self.db,"a"*64), {"status":"not_verified"})
            verify.assert_called_once_with("pay_test",expected_reference="order-test",
                expected_customer="cus_test",expected_cents=500,expected_billing_type="PIX")
            self.db.transaction.assert_not_called()
            self.event_ref.update.assert_not_called()

    def test_invalid_bound_method_rejected_without_provider_lookup(self):
        self.binding["billing_type"] = "OTHER"
        with patch.dict("os.environ", {"ASAAS_ENVIRONMENT":"sandbox",
                        "IVEPLAY_ASAAS_RECONCILIATION":"yes"}, clear=True), patch(
                        "asaas_sandbox_event_processor.verify_received") as verify:
            self.assertEqual(reconcile_event(self.db,"a"*64), {"status":"unmatched"})
            verify.assert_not_called()
            self.db.transaction.assert_not_called()
