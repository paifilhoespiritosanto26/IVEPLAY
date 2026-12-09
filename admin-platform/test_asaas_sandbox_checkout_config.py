import unittest
from unittest.mock import patch
from asaas_sandbox_checkout_config import sandbox_checkout_config


class SandboxCheckoutConfigTests(unittest.TestCase):
    def setUp(self):
        self.env = {"ASAAS_ENVIRONMENT":"sandbox","ASAAS_API_KEY":"$aact_hmlg_test",
                    "IVEPLAY_ASAAS_RECONCILIATION":"yes","IVEPLAY_ASAAS_TEST_CHARGE":"yes",
                    "IVEPLAY_ASAAS_TEST_CUSTOMER_ID":"cus_test"}

    def config(self, **changes):
        with patch.dict("os.environ", {**self.env, **changes}, clear=True):
            return sandbox_checkout_config()

    def test_default_boleto_enabled(self):
        self.assertEqual(self.config(), {"environment":"sandbox","billing_type":"BOLETO",
                                         "enabled":True,"amount_cents":500})

    def test_pix_opt_in(self):
        self.assertFalse(self.config(IVEPLAY_ASAAS_TEST_BILLING_TYPE="PIX")["enabled"])
        self.assertTrue(self.config(IVEPLAY_ASAAS_TEST_BILLING_TYPE="PIX",
                                    IVEPLAY_ASAAS_TEST_PIX_ENABLED="yes")["enabled"])

    def test_missing_or_invalid_configuration_fails_closed(self):
        for key,value in (("ASAAS_ENVIRONMENT","production"),("ASAAS_API_KEY",""),
                          ("ASAAS_API_KEY","production-key"),("IVEPLAY_ASAAS_RECONCILIATION","no"),
                          ("IVEPLAY_ASAAS_TEST_CHARGE","no"),("IVEPLAY_ASAAS_TEST_CUSTOMER_ID",""),
                          ("IVEPLAY_ASAAS_TEST_CUSTOMER_ID","../cus_bad"),
                          ("IVEPLAY_ASAAS_TEST_BILLING_TYPE","CREDIT_CARD")):
            with self.subTest(key=key,value=value):
                self.assertFalse(self.config(**{key:value})["enabled"])

    def test_never_exposes_customer_or_credentials(self):
        result = self.config()
        self.assertEqual(set(result), {"environment","billing_type","enabled","amount_cents"})
        self.assertNotIn("cus_test",str(result))
        self.assertNotIn("$aact_hmlg_test",str(result))
