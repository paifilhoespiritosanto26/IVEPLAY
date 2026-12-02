import json
import unittest
from unittest.mock import patch, MagicMock
from wallet_asaas_transport import parse_transfer, lookup_sandbox_transfer, NoRedirect
from wallet_payment_provider import PaymentsDisabled

class SandboxTransportTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_transfer(b'{"id":"transfer_1","status":"DONE"}',"transfer_1"),
                         {"reference":"transfer_1","provider_status":"DONE","mode":"sandbox"})

    def test_invalid_responses(self):
        for raw in (b"x"*65537, b"[]", b"invalid", b'{"id":"other","status":"DONE"}',
                    b'{"id":"transfer_1","status":null}', b'{"id":"transfer_1","status":""}'):
            with self.subTest(length=len(raw)), self.assertRaises(ValueError):
                parse_transfer(raw,"transfer_1")

    def test_redirect_rejected(self):
        with self.assertRaises(ValueError):
            NoRedirect().redirect_request(None,None,302,"",{}, "https://example.com")

    def test_disabled_by_default(self):
        with patch.dict("os.environ",{},clear=True), patch("wallet_asaas_transport.build_opener") as opener:
            with self.assertRaises(PaymentsDisabled):
                lookup_sandbox_transfer("transfer_1")
            opener.assert_not_called()

    def test_mocked_lookup(self):
        env={"IVEPLAY_ASAAS_SANDBOX_READ_ENABLED":"true",
             "IVEPLAY_ASAAS_SANDBOX_API_KEY":"$aact_hmlg_fixture"}
        with patch.dict("os.environ",env,clear=True), patch("wallet_asaas_transport.build_opener") as builder:
            response=MagicMock()
            response.status=200
            response.read.return_value=b'{"id":"transfer_1","status":"DONE"}'
            builder.return_value.open.return_value.__enter__.return_value=response
            result=lookup_sandbox_transfer("transfer_1")
            self.assertEqual(result["mode"],"sandbox")
            request=builder.return_value.open.call_args.args[0]
            self.assertEqual(request.get_method(),"GET")
            self.assertEqual(request.full_url,"https://api-sandbox.asaas.com/v3/transfers/transfer_1")
            self.assertEqual(builder.return_value.open.call_args.kwargs["timeout"],10)
            response.read.assert_called_once_with(65537)
            builder.return_value.open.side_effect=OSError("sensitive fixture")
            with self.assertRaisesRegex(RuntimeError,"^Sandbox transfer lookup failed$"):
                lookup_sandbox_transfer("transfer_1")
            builder.return_value.open.side_effect=None
            response.status=500
            with self.assertRaises(RuntimeError):
                lookup_sandbox_transfer("transfer_1")
