import unittest
from wallet_asaas_sandbox import prepare_authenticated_lookup, AsaasSandboxPreparation
from wallet_payment_provider import PaymentsDisabled

class SandboxAuthTests(unittest.TestCase):
    def test_sandbox_request(self):
        key = "$aact_hmlg_fixture_only"
        request = prepare_authenticated_lookup("transfer_123", {"IVEPLAY_ASAAS_SANDBOX_API_KEY":key})
        self.assertEqual(request.full_url,"https://api-sandbox.asaas.com/v3/transfers/transfer_123")
        self.assertEqual(request.get_method(),"GET")
        self.assertEqual(request.get_header("Access_token"),key)

    def test_reject_keys(self):
        for key in ("", "$aact_prod_fixture", "$aact_hmlg_bad\nheader"):
            with self.assertRaises(PaymentsDisabled):
                prepare_authenticated_lookup("transfer_123", {"IVEPLAY_ASAAS_SANDBOX_API_KEY":key})

    def test_reject_reference(self):
        for ref in ("../accounts", "https://api.asaas.com", "a?b"):
            with self.assertRaises(ValueError):
                prepare_authenticated_lookup(ref, {"IVEPLAY_ASAAS_SANDBOX_API_KEY":"$aact_hmlg_fixture"})

    def test_disabled_transport(self):
        with self.assertRaises(PaymentsDisabled):
            AsaasSandboxPreparation().lookup_payout("transfer_123")
        with self.assertRaises(PaymentsDisabled):
            AsaasSandboxPreparation().submit_payout(None)
