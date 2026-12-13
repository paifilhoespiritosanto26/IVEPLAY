import unittest
from mac_license_transition_preflight import preflight_mac_transition, MacTransitionError


def records(environment="production"):
    validated=dict(environment=environment, payment_id="pay_123", seller_id="seller",
                   installation_id="a"*32, plan_months=12, duration_days=365, amount_cents=2000)
    order=dict(validated, order_id="b"*64, status="payment_verified")
    validated["external_reference"]="iveplay-mac-"+order["order_id"]
    order["external_reference"]=validated["external_reference"]
    receipt=dict(validated, order_id=order["order_id"], verified=True,
                 verified_payment_id=validated["payment_id"],
                 external_reference=validated["external_reference"], access_granted=False,
                 wallet_credited=False)
    return validated,order,receipt


class TransitionTests(unittest.TestCase):
    def test_production_preflight(self):
        self.assertFalse(preflight_mac_transition(*records())["replayed"])

    def test_sandbox_cannot_grant_live_license(self):
        for position in range(3):
            rows=list(records())
            rows[position]["environment"]="sandbox"
            with self.subTest(position=position), self.assertRaises(MacTransitionError):
                preflight_mac_transition(*rows)

    def test_reject_inconsistent_receipt(self):
        for field,value in (("verified",False),("payment_id","pay_other"),
                            ("amount_cents",500),("order_id","c"*64),
                            ("access_granted",True),("wallet_credited",True),
                            ("verified_payment_id","pay_wrong")):
            rows=list(records())
            rows[2][field]=value
            with self.subTest(field=field),self.assertRaises(MacTransitionError):
                preflight_mac_transition(*rows)

    def test_reject_wrong_external_reference(self):
        for index in range(3):
            rows=list(records())
            rows[index]["external_reference"]="iveplay-mac-"+"c"*64
            with self.subTest(index=index), self.assertRaises(MacTransitionError):
                preflight_mac_transition(*rows)

    def test_all_supported_plans(self):
        for months, days, cents in ((3, 90, 500), (6, 180, 1000), (12, 365, 2000)):
            rows = records()
            for row in rows:
                row.update(plan_months=months, duration_days=days, amount_cents=cents)
            with self.subTest(months=months):
                self.assertFalse(preflight_mac_transition(*rows)["replayed"])

    def test_reject_equal_but_invalid_terms(self):
        for field, value in (("seller_id", None), ("seller_id", "bad/path"),
                             ("installation_id", "invalid"), ("plan_months", 1),
                             ("plan_months", 12.0), ("duration_days", 366),
                             ("duration_days", 365.0), ("amount_cents", 500),
                             ("amount_cents", 2000.0), ("amount_cents", True)):
            rows = records()
            for row in rows:
                row[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(MacTransitionError):
                preflight_mac_transition(*rows)

    def test_reject_missing_terms_in_all_records(self):
        for field in ("seller_id", "installation_id", "plan_months",
                      "duration_days", "amount_cents"):
            rows = records()
            for row in rows:
                del row[field]
            with self.subTest(field=field), self.assertRaises(MacTransitionError):
                preflight_mac_transition(*rows)

    def test_reject_partial_or_unrecorded_fulfillment(self):
        rows=records()
        rows[2]["access_granted"]=True
        with self.assertRaises(MacTransitionError):
            preflight_mac_transition(*rows)
        previous=dict(rows[0],order_id=rows[1]["order_id"])
        with self.assertRaises(MacTransitionError):
            preflight_mac_transition(*rows,prior_event=previous)

    def test_replay_and_conflict(self):
        rows=records()
        previous=dict(rows[0],order_id=rows[1]["order_id"])
        rows[2]["access_granted"]=True
        rows[2]["wallet_credited"]=True
        self.assertTrue(preflight_mac_transition(*rows,prior_event=previous)["replayed"])
        previous["payment_id"]="pay_different"
        with self.assertRaises(MacTransitionError):
            preflight_mac_transition(*rows,prior_event=previous)


if __name__=="__main__":
    unittest.main()
