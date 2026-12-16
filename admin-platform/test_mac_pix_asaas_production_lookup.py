"""Mocked tests: never call the real Asaas service."""
import os
import unittest
from unittest.mock import patch
from mac_pix_asaas_production_lookup import fetch_verified_production_mac_payment
from mac_pix_payment_validation import MacPaymentValidationError


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, limit):
        return self.payload


class ProductionLookupTests(unittest.TestCase):
    def setUp(self):
        self.order = dict(order_id="a"*64, installation_id="b"*32,
                          seller_id="seller", payment_id="pay_123",
                          customer_id="cus_123", environment="production",
                          billing_type="PIX", currency="BRL", status="bound",
                          external_reference="iveplay-mac-" + "a"*64,
                          amount_cents=2000)
        self.payment = (b'{"id":"pay_123","status":"RECEIVED","deleted":false,'
                        b'"externalReference":"iveplay-mac-' + b'a'*64
                        + b'","customer":"cus_123","billingType":"PIX","value":20.00}')

    def lookup(self, payload=None):
        def opener(request, timeout):
            self.assertEqual(request.full_url, "https://api.asaas.com/v3/payments/pay_123")
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(timeout, 8)
            return FakeResponse(self.payment if payload is None else payload)
        with patch.dict(os.environ, {"ASAAS_ENVIRONMENT": "production",
                                     "ASAAS_API_KEY": "test-only-credential-not-real"}):
            return fetch_verified_production_mac_payment(self.order, opener=opener)

    def test_verified_payment(self):
        receipt = self.lookup()
        self.assertTrue(receipt["verified"])
        self.assertEqual(receipt["amount_cents"], 2000)

    def test_rejects_wrong_amount(self):
        with self.assertRaises(MacPaymentValidationError):
            self.lookup(self.payment.replace(b'20.00', b'19.99'))

    def test_rejects_malformed_provider_response(self):
        with self.assertRaises(MacPaymentValidationError):
            self.lookup(b'{not json')

    def test_sandbox_is_never_queried(self):
        with patch.dict(os.environ, {"ASAAS_ENVIRONMENT": "sandbox"}):
            with self.assertRaises(MacPaymentValidationError):
                fetch_verified_production_mac_payment(
                    self.order, opener=lambda *args, **kwargs: self.fail("Network called"))

    def test_invalid_payment_id_is_never_queried(self):
        self.order["payment_id"] = "../private"
        with self.assertRaises(MacPaymentValidationError):
            self.lookup()


if __name__ == "__main__":
    unittest.main()
