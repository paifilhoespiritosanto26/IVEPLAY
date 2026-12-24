import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
import mp_account_check as mp


class AccountCheck(unittest.TestCase):
    def setUp(self):
        self.env = {"MP_PRODUCTION_ACCESS_TOKEN": "fake", "MP_PRODUCTION_SELLER_ID": "123"}
        self.profile = {"id": 123, "tags": [], "site_id": "MLB"}

    def test_get_only(self):
        with patch.object(mp, "build_opener") as build:
            response = build.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.headers.get_content_type.return_value = "application/json"
            response.read.return_value = mp.json.dumps(self.profile).encode()
            self.assertEqual(mp.check(self.env), "account_matched")
            request = build.return_value.open.call_args.args[0]
            self.assertEqual(request.get_method(), "GET")
            self.assertEqual(request.full_url, "https://api.mercadopago.com/users/me")
            self.assertIsNone(request.data)
            self.assertIsNone(mp.RejectRedirect().redirect_request(None))

    def test_no_network_for_missing_settings(self):
        reader = Mock()
        for env in ({},dict(self.env, MP_PRODUCTION_ACCESS_TOKEN="TEST-123"),
                    dict(self.env, MP_PRODUCTION_SELLER_ID="")):
            self.assertNotEqual(mp.check(env, reader), "account_matched")
        reader.assert_not_called()

    def test_reject_unknown_sellers(self):
        for change in [dict(tags=["test_user"]),dict(site_id="MLA"),dict(id=456),dict(tags=None)]:
            self.assertNotEqual(mp.check(self.env, lambda _: dict(self.profile, **change)), "account_matched")

    def test_errors_are_redacted(self):
        for error in [HTTPError("fake",403,"fake",{},None),TimeoutError("fake")]:
            self.assertIn(mp.check(self.env, Mock(side_effect=error)), ("access_denied","unavailable"))
