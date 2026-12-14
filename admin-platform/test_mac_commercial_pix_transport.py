"""Transport tests use mocks only; no external HTTP requests."""
import os
import unittest
from unittest.mock import patch
from mac_commercial_pix_transport import create_reserved_pix, retrieve_pix_qr, _request
from asaas_payment_reconciliation import ReconciliationError


class PixTransportTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "IVEPLAY_COMMERCIAL_MAC_ENABLED": "yes",
            "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT": "production",
            "IVEPLAY_COMMERCIAL_PIX_TRANSPORT_ENABLED": "yes",
            "IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED": "yes",
            "IVEPLAY_COMMERCIAL_ASAAS_READ_KEY": "$aact_prod_FAKE_READ",
            "IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY": "$aact_prod_FAKE_WRITE",
        }
        self.payload = dict(customer="cus_test", billingType="PIX", value=20,
            dueDate="2026-12-15", externalReference="iveplay-mac-"+"a"*64,
            description="IVEPLAY - licença de aplicativo")

    def test_disabled_default(self):
        with patch.dict(os.environ,{},clear=True), patch("mac_commercial_pix_transport._request") as req:
            with self.assertRaises(ReconciliationError):
                create_reserved_pix(self.payload)
            with self.assertRaises(ReconciliationError):
                retrieve_pix_qr("pay_test")
            req.assert_not_called()

    def test_charge_requires_separate_opt_in(self):
        with patch.dict(os.environ,dict(self.env,IVEPLAY_COMMERCIAL_PIX_CHARGE_ENABLED="no"),clear=True), patch("mac_commercial_pix_transport._request") as req:
            with self.assertRaises(ReconciliationError):
                create_reserved_pix(self.payload)
            req.assert_not_called()

    def test_charge_exact_payload_once(self):
        with patch.dict(os.environ,self.env,clear=True), patch("mac_commercial_pix_transport._request",return_value={"id":"pay_test"}) as req:
            self.assertEqual(create_reserved_pix(self.payload),"pay_test")
            req.assert_called_once_with("https://api.asaas.com/v3/payments",
                "$aact_prod_FAKE_WRITE",payload=self.payload)

    def test_qr_uses_read_key(self):
        with patch.dict(os.environ,self.env,clear=True), patch("mac_commercial_pix_transport._request",return_value={"payload":"TEST"}) as req:
            self.assertEqual(retrieve_pix_qr("pay_test"),{"payload":"TEST"})
            req.assert_called_once_with("https://api.asaas.com/v3/payments/pay_test/pixQrCode",
                "$aact_prod_FAKE_READ",limit=524288)

    def test_sandbox_and_emulator_refused(self):
        for changes in ({"IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT":"sandbox"},
                        {"FIRESTORE_EMULATOR_HOST":"localhost:8080"},
                        {"IVEPLAY_COMMERCIAL_ASAAS_WRITE_KEY":"$aact_hmlg_FAKE"}):
            with self.subTest(changes=changes), patch.dict(os.environ,dict(self.env,**changes),clear=True), patch("mac_commercial_pix_transport._request") as req:
                with self.assertRaises(ReconciliationError):
                    create_reserved_pix(self.payload)
                req.assert_not_called()

    def test_bad_payload_refused(self):
        with patch.dict(os.environ,self.env,clear=True), patch("mac_commercial_pix_transport._request") as req:
            for changes in (dict(value=1),dict(billingType="BOLETO"),dict(dueDate="2026-02-30"),
                            dict(externalReference="other"),dict(customer="cus_fixture_fake")):
                with self.subTest(changes=changes), self.assertRaises(ReconciliationError):
                    create_reserved_pix(dict(self.payload,**changes))
            req.assert_not_called()

    def test_uncertain_post_never_retried(self):
        with patch.dict(os.environ,self.env,clear=True), patch("mac_commercial_pix_transport._request",side_effect=ReconciliationError("uncertain")) as req:
            with self.assertRaises(ReconciliationError):
                create_reserved_pix(self.payload)
            self.assertEqual(req.call_count,1)

    def test_network_error_sanitized(self):
        with patch("mac_commercial_pix_transport.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect=OSError("PRIVATE_TOKEN")
            with self.assertRaisesRegex(ReconciliationError,"Commercial PIX requires reconciliation") as error:
                _request("https://api.asaas.com/v3/payments","FAKE",payload=self.payload)
            self.assertNotIn("PRIVATE_TOKEN",str(error.exception))
            self.assertEqual(opener.return_value.open.call_count,1)

if __name__ == "__main__":
    unittest.main()
