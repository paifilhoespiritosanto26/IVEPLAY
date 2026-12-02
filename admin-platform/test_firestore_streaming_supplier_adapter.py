import unittest
from firestore_streaming_supplier_adapter import TrialResult, prepare_request, validate_result

class SupplierAdapterTests(unittest.TestCase):
    def setUp(self):
        self.device = dict(id="device", owner_id="seller", app="pro", blocked=False)

    def test_request(self):
        req = prepare_request(self.device, "seller", "seller", "request", True, True)
        self.assertEqual(req.request_id, "request")

    def test_other_owner(self):
        with self.assertRaises(PermissionError):
            prepare_request(self.device, "seller", "other", "request", True, True)

    def test_blocked_or_disabled(self):
        for device, enabled, validated in [(dict(self.device, blocked=True), True, True),
                                            (self.device, False, True), (self.device, True, False)]:
            with self.assertRaises(PermissionError):
                prepare_request(device, "seller", "seller", "request", enabled, validated)

    def test_supplier_expiry(self):
        for expiry in (1800, 7200, 86400):
            result = TrialResult(1000 + expiry, {"token": "mock"})
            self.assertEqual(validate_result(result, 1000).expires_at, 1000 + expiry)
            self.assertNotIn("mock", repr(result))

    def test_invalid_response(self):
        for result in (None, TrialResult(1000, {"token": "mock"}),
                       TrialResult(True, {"token": "mock"}), TrialResult(2000, {})):
            with self.assertRaises(ValueError):
                validate_result(result, 1000)
