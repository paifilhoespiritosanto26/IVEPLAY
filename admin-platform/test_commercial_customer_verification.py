import os
import unittest
from unittest.mock import patch
from commercial_customer_verification import verify_customer,CustomerVerificationError

class CustomerVerificationTests(unittest.TestCase):
    def setUp(self):
        self.env={"IVEPLAY_COMMERCIAL_ENROLLMENT_ENABLED":"yes","IVEPLAY_COMMERCIAL_MAC_ENABLED":"yes",
                  "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT":"production","IVEPLAY_COMMERCIAL_ASAAS_READ_KEY":"$aact_prod_example"}
        self.row={"id":"cus_verified","deleted":False,"cpfCnpj":"12345678901"}
        p=patch("commercial_customer_verification._request",return_value=self.row)
        self.request=p.start()
        self.addCleanup(p.stop)
    def verify(self,customer="cus_verified",tax="123.456.789-01"):
        with patch.dict(os.environ,self.env,clear=True):
            return verify_customer(customer,tax)
    def test_only_identity_returned(self):
        self.assertEqual(self.verify(),"cus_verified")
        self.request.assert_called_once_with("https://api.asaas.com/v3/customers/cus_verified","$aact_prod_example")
    def test_wrong_identity_rejected(self):
        with self.assertRaises(CustomerVerificationError):self.verify(tax="12345678902")
    def test_deleted_customer_rejected(self):
        self.row["deleted"]=True
        with self.assertRaises(CustomerVerificationError):self.verify()
    def test_wrong_provider_id_rejected(self):
        self.row["id"]="cus_other"
        with self.assertRaises(CustomerVerificationError):self.verify()
    def test_synthetic_id_rejected(self):
        with self.assertRaises(CustomerVerificationError):self.verify(customer="cus_fixture_example")
        self.request.assert_not_called()
    def test_sandbox_or_disabled_never_calls_provider(self):
        for key,value in (("IVEPLAY_COMMERCIAL_MAC_ENABLED","no"),("IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT","sandbox"),("IVEPLAY_COMMERCIAL_ASAAS_READ_KEY","$aact_sandbox_example"),("FIRESTORE_EMULATOR_HOST","localhost:8080")):
            with patch.dict(os.environ,dict(self.env,**{key:value}),clear=True),self.assertRaises(CustomerVerificationError):
                verify_customer("cus_verified","12345678901")
        self.request.assert_not_called()
