import json
import unittest
from email.message import Message
from io import BytesIO
from unittest.mock import Mock
from check_connected_host import HOST, check


def server(**overrides):
    config = dict(portal_url=HOST+"/activation-preview", registration_only_enabled=True,
                  app_check_registration_required=True, customer_recovery_enabled=False)
    config.update(overrides)
    def response(url,timeout):
        mime,body = {
            HOST+"/api/device/portal-config": ("application/json",json.dumps(config).encode()),
            HOST+"/activation-preview": ("text/html",b"<html>"),
            HOST+"/activation-checkout": ("text/html",b"<html>"),
            HOST+"/activation-checkout.js": ("application/javascript",b"'use strict'"),
        }[url]
        stream = BytesIO(body)
        stream.status = 200
        stream.headers = Message()
        stream.headers["Content-Type"] = mime
        return stream
    return Mock(open=Mock(side_effect=response))


class ConnectedHost(unittest.TestCase):
    def test_ready(self):
        opener = server()
        check(opener)
        self.assertEqual(opener.open.call_count,4)

    def test_wrong_host(self):
        with self.assertRaises(RuntimeError):
            check(server(portal_url="https://example.org/activation-preview"))

    def test_app_check_disabled(self):
        with self.assertRaises(RuntimeError):
            check(server(app_check_registration_required=False))

    def test_host_returns_panel_error(self):
        stream = BytesIO(b'{"error":"Unavailable in panel homologation"}')
        stream.status = 404
        with self.assertRaises(RuntimeError):
            check(Mock(open=Mock(return_value=stream)))
