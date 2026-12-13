import os
import unittest
from unittest.mock import Mock, patch
from asaas_payment_reconciliation import (
    ReconciliationError, retrieve_commercial_mac_payment, retrieve_production_mac_payment,
)


class CommercialProviderTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "ASAAS_ENVIRONMENT":"sandbox",
            "ASAAS_API_KEY":"$aact_hmlg_test",
            "IVEPLAY_COMMERCIAL_MAC_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT":"production",
            "IVEPLAY_COMMERCIAL_ASAAS_READ_KEY":"$aact_prod_test",
        }

    def test_commercial_lookup_preserves_sandbox_configuration(self):
        with patch.dict(os.environ,self.env,clear=True), patch(
                "asaas_payment_reconciliation.urllib.request.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = b'{"id":"pay_123","status":"RECEIVED","value":20}'
            self.assertEqual(retrieve_commercial_mac_payment("pay_123")["id"],"pay_123")
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,"https://api.asaas.com/v3/payments/pay_123")
            self.assertEqual(request.get_method(),"GET")
            self.assertEqual(request.get_header("Access_token"),"$aact_prod_test")
            self.assertEqual(os.environ["ASAAS_ENVIRONMENT"],"sandbox")
            self.assertEqual(os.environ["ASAAS_API_KEY"],"$aact_hmlg_test")
            with self.assertRaises(ReconciliationError):
                retrieve_production_mac_payment("pay_123")

    def test_commercial_disabled_or_wrong_credentials_never_call_provider(self):
        for key,value in (
            ("IVEPLAY_COMMERCIAL_MAC_ENABLED","no"),
            ("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT","sandbox"),
            ("IVEPLAY_COMMERCIAL_ASAAS_READ_KEY","$aact_hmlg_test"),
            ("FIRESTORE_EMULATOR_HOST","localhost:8080"),
        ):
            with self.subTest(key=key),patch.dict(os.environ,dict(self.env,**{key:value}),clear=True),patch(
                    "asaas_payment_reconciliation.urllib.request.build_opener") as opener:
                with self.assertRaises(ReconciliationError):
                    retrieve_commercial_mac_payment("pay_123")
                opener.assert_not_called()
