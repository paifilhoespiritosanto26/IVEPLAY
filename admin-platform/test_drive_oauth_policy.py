import unittest
import hashlib
import base64
from urllib.parse import urlsplit, parse_qs
from drive_oauth_policy import authorization_request, REDIRECT_URI, SCOPE

class DriveOAuthPolicyTests(unittest.TestCase):
    def test_scope_and_pkce(self):
        result = authorization_request("test.apps.googleusercontent.com", REDIRECT_URI)
        url = urlsplit(result["url"])
        params = parse_qs(url.query)
        self.assertEqual(url.netloc, "accounts.google.com")
        self.assertEqual(params["scope"], [SCOPE])
        self.assertEqual(SCOPE, "https://www.googleapis.com/auth/drive.file")
        self.assertEqual(params["redirect_uri"], [REDIRECT_URI])
        self.assertEqual(params["state"], [result["state"]])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        expected = base64.urlsafe_b64encode(hashlib.sha256(result["verifier"].encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        self.assertEqual(params["code_challenge"], [expected])
        self.assertNotIn(result["verifier"], result["url"])

    def test_unique_attempts(self):
        a = authorization_request("test.apps.googleusercontent.com", REDIRECT_URI)
        b = authorization_request("test.apps.googleusercontent.com", REDIRECT_URI)
        self.assertNotEqual(a["state"], b["state"])
        self.assertNotEqual(a["verifier"], b["verifier"])

    def test_reject_unexpected_configuration(self):
        for client, redirect in [("invalid", REDIRECT_URI), ("test.apps.googleusercontent.com", "https://example.com/callback"), ("bad id.apps.googleusercontent.com", REDIRECT_URI)]:
            with self.assertRaises(ValueError):
                authorization_request(client, redirect)

    def test_token_exchange_parameters(self):
        from drive_oauth_policy import token_exchange_parameters
        client = "test.apps.googleusercontent.com"
        attempt = authorization_request(client, REDIRECT_URI)
        args = [client, "fake-secret", REDIRECT_URI, "fake-code", attempt["state"], attempt["state"], attempt["verifier"]]
        params = token_exchange_parameters(*args)
        self.assertEqual(params["grant_type"], "authorization_code")
        self.assertEqual(params["code_verifier"], attempt["verifier"])
        for index, value in [(2, "https://example.com"), (3, ""), (4, "wrong-state"), (6, "short")]:
            invalid = args.copy()
            invalid[index] = value
            with self.assertRaises(ValueError):
                token_exchange_parameters(*invalid)

    def test_exchange_http_response(self):
        import json
        from unittest.mock import patch, MagicMock
        from drive_oauth_policy import exchange_authorization_code, TOKEN_ENDPOINT
        client = "test.apps.googleusercontent.com"
        attempt = authorization_request(client, REDIRECT_URI)
        args = (client, "fake-secret", REDIRECT_URI, "fake-code", attempt["state"], attempt["state"], attempt["verifier"])
        payload = {"access_token": "fake-token", "token_type": "Bearer", "scope": SCOPE}
        with patch("urllib.request.build_opener") as builder:
            response = builder.return_value.open.return_value.__enter__.return_value
            response.read.return_value = json.dumps(payload).encode()
            self.assertEqual(exchange_authorization_code(*args), payload)
            request = builder.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url, TOKEN_ENDPOINT)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(builder.return_value.open.call_args.kwargs["timeout"], 15)
            for invalid in ({}, {**payload, "scope": SCOPE + " extra"}, {**payload, "token_type": "invalid"}):
                response.read.return_value = json.dumps(invalid).encode()
                with self.assertRaises(RuntimeError):
                    exchange_authorization_code(*args)
            response.read.return_value = b"x" * 65537
            with self.assertRaises(RuntimeError):
                exchange_authorization_code(*args)


    def test_refresh_access_token(self):
        from unittest.mock import patch
        from drive_oauth_policy import refresh_access_token
        with patch("drive_oauth_policy._token_request") as send:
            send.return_value = {"access_token": "fake"}
            self.assertEqual(refresh_access_token("test.apps.googleusercontent.com", "secret", "refresh"), {"access_token": "fake"})
            self.assertEqual(send.call_args.args[0], {"client_id": "test.apps.googleusercontent.com", "client_secret": "secret", "refresh_token": "refresh", "grant_type": "refresh_token"})
            for args in (("invalid", "secret", "refresh"), ("test.apps.googleusercontent.com", "", "refresh"), ("test.apps.googleusercontent.com", "secret", "")):
                with self.assertRaises(ValueError):
                    refresh_access_token(*args)
            self.assertEqual(send.call_count, 1)

    def test_refresh_response_scope(self):
        import json
        from unittest.mock import patch
        from drive_oauth_policy import refresh_access_token
        with patch("urllib.request.build_opener") as builder:
            response = builder.return_value.open.return_value.__enter__.return_value
            payload = {"access_token": "fake-token", "token_type": "Bearer"}
            for valid in (payload, {**payload, "scope": SCOPE}):
                response.read.return_value = json.dumps(valid).encode()
                self.assertEqual(refresh_access_token("test.apps.googleusercontent.com", "secret", "refresh"), valid)
            for scope in ("", SCOPE + " extra", "other"):
                response.read.return_value = json.dumps({**payload, "scope": scope}).encode()
                with self.assertRaises(RuntimeError):
                    refresh_access_token("test.apps.googleusercontent.com", "secret", "refresh")
