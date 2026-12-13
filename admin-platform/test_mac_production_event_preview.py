import os
import unittest
from unittest.mock import Mock
from mac_production_event_preview import rehearse_received_event
from mac_production_event_plan import MacEventError
from mac_license_transition_preflight import MacTransitionError
from test_mac_production_transaction_preview import PreviewTransactionTests


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class EventIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = PreviewTransactionTests("test_atomic_success_and_replay")
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.token = "a"*40
        self.payload = {"id":"evt_test", "event":"PAYMENT_RECEIVED",
                        "payment":{"id":self.fixture.pid,"value":99999}}
        self.lookup = Mock(return_value=self.fixture.payment)

    def run_event(self, token=None):
        f = self.fixture
        return rehearse_received_event(f.db,self.payload,
            self.token if token is None else token,self.token,self.lookup,f.now)

    def test_verified_event_fulfills_and_replays_without_second_deposit(self):
        first = self.run_event()
        self.assertEqual(first["status"],"fulfilled")
        self.assertFalse(first["replayed"])
        self.assertTrue(self.run_event()["replayed"])
        self.payload["id"]="evt_second"
        self.assertTrue(self.run_event()["replayed"])
        f = self.fixture
        self.assertEqual(f.doc("preview_mac_wallets","seller").get().to_dict()["available_cents"],2900)
        self.assertEqual(len(list(f.db.collection("preview_mac_deposits").stream())),1)

    def test_false_confirmation_never_fulfills(self):
        self.lookup.return_value = dict(self.fixture.payment,status="PENDING")
        with self.assertRaises(MacTransitionError):
            self.run_event()
        self.fixture.assert_unchanged()
        self.lookup.return_value = self.fixture.payment
        self.assertFalse(self.run_event()["replayed"])

    def test_manual_review_cannot_fulfill_even_if_provider_received(self):
        from mac_production_event_plan import plan_mac_received_event
        f = self.fixture
        key, candidate = plan_mac_received_event(self.payload,self.token,self.token,f.now)
        inbox = f.doc("preview_mac_inbox",key)
        inbox.set(dict(candidate,status="manual_review"))
        with self.assertRaises(MacEventError):
            self.run_event()
        f.assert_unchanged()
        self.assertEqual(inbox.get().to_dict()["status"],"manual_review")

    def test_success_commits_inbox_and_deposit_together(self):
        from mac_production_event_plan import plan_mac_received_event
        f = self.fixture
        key, _ = plan_mac_received_event(self.payload,self.token,self.token,f.now)
        result = self.run_event()
        inbox = f.doc("preview_mac_inbox",key).get().to_dict()
        self.assertEqual(inbox["status"],"fulfilled")
        self.assertEqual(inbox["expires_at"],result["expires_at"])
        self.assertEqual(inbox["order_id"],f.order_id)
        self.assertTrue(f.doc("preview_mac_deposits",f.pid).get().exists)

    def test_invalid_token_never_calls_provider(self):
        with self.assertRaises(MacEventError):
            self.run_event("b"*40)
        self.lookup.assert_not_called()
        self.fixture.assert_unchanged()
