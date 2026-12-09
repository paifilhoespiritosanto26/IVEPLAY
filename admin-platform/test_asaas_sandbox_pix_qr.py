import base64
import json
import unittest
from decimal import Decimal
from unittest.mock import Mock, patch
from asaas_sandbox_pix_qr import get_bound_pix_qr
from asaas_payment_reconciliation import ReconciliationError


class SandboxPixQrTests(unittest.TestCase):
    def setUp(self):
        self.env = {"ASAAS_ENVIRONMENT":"sandbox","ASAAS_API_KEY":"$aact_hmlg_test",
                    "IVEPLAY_ASAAS_RECONCILIATION":"yes","IVEPLAY_ASAAS_TEST_PIX_ENABLED":"yes"}
        self.db = Mock()
        self.binding = {"environment":"sandbox","purpose":"panel_sale_test","seller_id":"founder",
                        "billing_type":"PIX","amount_cents":500,"customer_id":"cus_test",
                        "external_reference":"iveplay-sandbox-"+"a"*32}
        self.db.collection.return_value.document.return_value.get.return_value.to_dict.return_value = self.binding
        self.payment = {"status":"PENDING","deleted":False,"billingType":"PIX",
                        "customer":"cus_test","externalReference":self.binding["external_reference"],
                        "value":Decimal("5.00")}
        self.qr = {"encodedImage":base64.b64encode(b"\x89PNG\r\n\x1a\n").decode(),
                   "payload":"TEST-SANDBOX-ONLY","expirationDate":"2026-12-31 23:59:59"}

    def lookup(self):
        return get_bound_pix_qr(self.db,seller_id="founder",payment_id="pay_test")

    def test_disabled_and_production(self):
        for change in ({"ASAAS_ENVIRONMENT":"production"},{"IVEPLAY_ASAAS_TEST_PIX_ENABLED":"no"},
                       {"ASAAS_API_KEY":"production-key"},{"IVEPLAY_ASAAS_RECONCILIATION":"no"}):
            with self.subTest(change=change), patch.dict("os.environ",{**self.env,**change},clear=True):
                with self.assertRaises(ReconciliationError):
                    self.lookup()
        self.db.collection.assert_not_called()

    def test_invalid_payment_id(self):
        with patch.dict("os.environ",self.env,clear=True):
            for bad in ("../pay_test","",None,"pay_a/b"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    get_bound_pix_qr(self.db,seller_id="founder",payment_id=bad)
        self.db.collection.assert_not_called()

    def test_binding_mismatch_before_network(self):
        original = dict(self.binding)
        with patch.dict("os.environ",self.env,clear=True), patch("asaas_sandbox_pix_qr.retrieve_payment") as lookup:
            for change in ({"seller_id":"other"},{"billing_type":"BOLETO"},{"amount_cents":True},
                           {"external_reference":"wrong"},{"environment":"production"},{"purpose":"other"}):
                with self.subTest(change=change), self.assertRaises(ReconciliationError):
                    self.binding.clear()
                    self.binding.update({**original,**change})
                    self.lookup()
            lookup.assert_not_called()

    def test_payment_mismatch_before_qr_lookup(self):
        with patch.dict("os.environ",self.env,clear=True), patch("asaas_sandbox_pix_qr.urllib.request.build_opener") as opener:
            for change in ({"status":"RECEIVED"},{"deleted":True},{"billingType":"BOLETO"},
                           {"customer":"cus_other"},{"externalReference":"wrong"},{"value":Decimal("4.99")}):
                with self.subTest(change=change), patch("asaas_sandbox_pix_qr.retrieve_payment",return_value={**self.payment,**change}):
                    with self.assertRaises(ReconciliationError):
                        self.lookup()
            opener.assert_not_called()

    def test_success_and_malformed_responses(self):
        with patch.dict("os.environ",self.env,clear=True), patch("asaas_sandbox_pix_qr.retrieve_payment",return_value=self.payment), patch("asaas_sandbox_pix_qr.urllib.request.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps(self.qr).encode()
            result = self.lookup()
            self.assertEqual(result["environment"],"sandbox")
            self.assertEqual(result["amount_cents"],500)
            self.assertEqual(result["payload"],self.qr["payload"])
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,"https://api-sandbox.asaas.com/v3/payments/pay_test/pixQrCode")
            self.assertEqual(request.get_method(),"GET")
            for change in ({"encodedImage":"not-base64"},{"payload":""},{"expirationDate":None},
                           {"payload":"bad\nvalue"},{"encodedImage":base64.b64encode(b"not png").decode()}):
                with self.subTest(change=change), self.assertRaises(ReconciliationError):
                    response.read.return_value = json.dumps({**self.qr,**change}).encode()
                    self.lookup()
        self.db.transaction.assert_not_called()
