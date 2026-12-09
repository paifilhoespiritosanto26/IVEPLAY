import unittest
from unittest.mock import Mock, patch
from asaas_sandbox_charge_create import create_test_charge
from asaas_payment_reconciliation import ReconciliationError


class SandboxPixOptInTests(unittest.TestCase):
    def test_disabled_pix_and_invalid_method_do_not_contact_provider(self):
        base = {"ASAAS_ENVIRONMENT":"sandbox",
                "IVEPLAY_ASAAS_RECONCILIATION":"yes",
                "IVEPLAY_ASAAS_TEST_CHARGE":"yes",
                "ASAAS_API_KEY":"$aact_hmlg_test",
                "IVEPLAY_ASAAS_TEST_CUSTOMER_ID":"cus_test"}
        for method, error in (("PIX", ReconciliationError), ("CREDIT_CARD", ValueError)):
            db = Mock()
            with self.subTest(method=method), patch.dict("os.environ", {
                **base, "IVEPLAY_ASAAS_TEST_BILLING_TYPE":method}, clear=True), patch(
                "asaas_sandbox_charge_create.urllib.request.build_opener") as opener:
                with self.assertRaises(error):
                    create_test_charge(db, seller_id="founder", request_id="a"*32)
                db.collection.assert_not_called()
                opener.assert_not_called()

    def test_production_is_rejected_even_when_pix_enabled(self):
        db = Mock()
        with patch.dict("os.environ", {"ASAAS_ENVIRONMENT":"production",
                "IVEPLAY_ASAAS_TEST_BILLING_TYPE":"PIX",
                "IVEPLAY_ASAAS_TEST_PIX_ENABLED":"yes"}, clear=True):
            with self.assertRaises(ReconciliationError):
                create_test_charge(db, seller_id="founder", request_id="a"*32)
        db.collection.assert_not_called()
