import unittest
from mac_production_event_plan import (
    MacEventError, plan_mac_received_event, plan_mac_event_admission,
)


class ProductionEventTests(unittest.TestCase):
    def setUp(self):
        self.token = "a"*40
        self.payload = {"id":"evt_1","event":"PAYMENT_RECEIVED",
                        "payment":{"id":"pay_123","value":20,"status":"RECEIVED"}}

    def candidate(self):
        return plan_mac_received_event(self.payload,self.token,self.token,100)

    def test_untrusted_fields_never_authorize_fulfillment(self):
        key, candidate = self.candidate()
        self.assertEqual(len(key),64)
        self.assertEqual(candidate["status"],"pending_verification")
        self.assertNotIn("value",candidate)
        self.assertNotIn("access_granted",candidate)
        self.assertNotIn("wallet_credited",candidate)
        self.payload["payment"].update(value=99999,status="PENDING")
        self.assertEqual(self.candidate(),(key,candidate))

    def test_wrong_token_rejected(self):
        for supplied in ("", "b"*40, None):
            with self.assertRaises(MacEventError):
                plan_mac_received_event(self.payload,supplied,self.token,100)

    def test_other_events_not_admitted(self):
        for event in ("PAYMENT_CREATED","PAYMENT_CONFIRMED","PAYMENT_REFUNDED"):
            self.payload["event"]=event
            self.assertIsNone(self.candidate())

    def test_duplicate_and_conflicting_event(self):
        _, candidate = self.candidate()
        self.assertEqual(plan_mac_event_admission(candidate,None),"create")
        self.assertEqual(plan_mac_event_admission(candidate,dict(candidate,status="fulfilled")),"replay")
        with self.assertRaises(MacEventError):
            plan_mac_event_admission(candidate,dict(candidate,payment_id="pay_other"))

    def test_malformed_payment_rejected(self):
        for pid in ("pay_fixture_123","pay_../other",None):
            self.payload["payment"]["id"]=pid
            with self.assertRaises(MacEventError):
                self.candidate()
