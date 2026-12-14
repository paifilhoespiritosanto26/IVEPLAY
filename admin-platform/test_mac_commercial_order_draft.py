import unittest
from mac_commercial_order_draft import draft_commercial_order
from mac_license_transition_preflight import MacTransitionError


class CommercialOrderDraftTests(unittest.TestCase):
    def setUp(self):
        self.args = dict(order_id="a"*64, installation_id="b"*32,
                         seller_id="seller_test", customer_id="cus_test",
                         plan_months=12, now=1000,
                         device=dict(owner_id="seller_test", blocked=False,
                                     app="pro", license_kind="trial",
                                     mac="02:00:00:00:00:01", key_hash="c"*64,
                                     expires_at=900, trial_started_at=100))

    def test_three_plans(self):
        for months, days, cents in ((3,90,500),(6,180,1000),(12,365,2000)):
            with self.subTest(months=months):
                order = draft_commercial_order(**dict(self.args, plan_months=months))
                self.assertEqual((order["duration_days"],order["amount_cents"]), (days,cents))
                self.assertEqual(order["status"],"draft")
                self.assertEqual(order["external_reference"],"iveplay-mac-"+"a"*64)
                self.assertNotIn("payment_id",order)

    def test_renewal(self):
        order = draft_commercial_order(**dict(self.args, device=dict(self.args["device"],license_kind="paid")))
        self.assertEqual(order["operation"],"renewal")

    def test_invalid_inputs(self):
        for changes in (dict(plan_months=True),dict(plan_months=1),
                        dict(customer_id="cus_fixture_fake"),dict(pending_order={}),
                        dict(seller_id="other"),dict(order_id="invalid")):
            with self.subTest(changes=changes), self.assertRaises(MacTransitionError):
                draft_commercial_order(**dict(self.args,**changes))

    def test_ineligible_device(self):
        for changes in (dict(blocked=True),dict(retired=True),dict(recovery_pending=True),
                        dict(license_kind="founder_permanent"),dict(expires_at=True),
                        dict(trial_started_at=1001),dict(owner_id="other")):
            with self.subTest(changes=changes), self.assertRaises(MacTransitionError):
                draft_commercial_order(**dict(self.args,device=dict(self.args["device"],**changes)))

    def test_does_not_change_device(self):
        before = dict(self.args["device"])
        draft_commercial_order(**self.args)
        self.assertEqual(self.args["device"],before)


if __name__ == "__main__":
    unittest.main()
