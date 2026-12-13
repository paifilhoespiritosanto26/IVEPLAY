import unittest
from mac_license_transition_preflight import preflight_mac_transition, MacTransitionError, plan_mac_device_transition, validate_mac_provider_payment, plan_mac_fulfillment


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


class DeviceTransitionTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.rows = records()
        self.device = dict(owner_id="seller", blocked=False, license_kind="trial",
                           app="pro", mac="02:11:22:33:44:55", key_hash="f"*64,
                           expires_at=self.now-10, trial_started_at=self.now-259210)
        self.rows[1].update(key_hash=self.device["key_hash"], app="pro",
                            mac=self.device["mac"], license_expires_at=self.device["expires_at"],
                            operation="activation")

    def plan(self):
        return plan_mac_device_transition(*self.rows, self.device, self.now)

    def test_expired_device_activates_from_current_time(self):
        result = self.plan()
        self.assertEqual(result["expires_at"], self.now+365*86400)
        self.assertEqual(result["license_kind"], "paid")
        self.assertEqual(result["trial_started_at"], self.device["trial_started_at"])
        self.assertEqual(self.device["license_kind"], "trial")

    def test_first_activation_without_trial_or_license_kind(self):
        del self.device["license_kind"]
        self.device.update(expires_at=None, trial_started_at=None)
        self.rows[1]["license_expires_at"] = None
        result = self.plan()
        self.assertEqual(result["license_kind"], "paid")
        self.assertEqual(result["expires_at"], self.now+365*86400)
        self.assertEqual(result["trial_started_at"], self.now)

    def test_reject_ambiguous_legacy_license(self):
        del self.device["license_kind"]
        with self.assertRaises(MacTransitionError):
            self.plan()

    def test_renewal_preserves_remaining_time(self):
        self.device.update(license_kind="paid", expires_at=self.now+100)
        self.rows[1].update(operation="renewal", license_expires_at=self.now+100)
        self.assertEqual(self.plan()["expires_at"], self.now+100+365*86400)

    def test_reject_changed_or_protected_device(self):
        for key, value in (("owner_id","other"), ("blocked",True), ("retired",True),
                           ("archived_at",1), ("recovery_pending",True),
                           ("license_kind","founder_permanent"), ("key_hash","e"*64),
                           ("expires_at",self.now), ("app","premium"),
                           ("mac","02:11:22:33:44:56")):
            with self.subTest(key=key):
                old = self.device.get(key)
                self.device[key] = value
                try:
                    with self.assertRaises(MacTransitionError):
                        self.plan()
                finally:
                    self.device[key] = old

    def test_sandbox_cannot_plan_live_transition(self):
        self.rows[2]["environment"] = "sandbox"
        with self.assertRaises(MacTransitionError):
            self.plan()


class ProviderPaymentTests(unittest.TestCase):
    def setUp(self):
        from decimal import Decimal
        self.order = records()[1]
        self.order.update(customer_id="cus_test", billing_type="PIX")
        self.payment = dict(id=self.order["payment_id"], status="RECEIVED", deleted=False,
                            billingType="PIX", customer="cus_test",
                            externalReference=self.order["external_reference"],
                            value=Decimal("20.00"), netValue=Decimal("19.00"))

    def test_verified_amount_and_fee(self):
        validated, receipt = validate_mac_provider_payment(self.payment, self.order)
        self.assertEqual(validated["amount_cents"], 2000)
        self.assertEqual(receipt["net_cents"], 1900)
        self.assertEqual(receipt["provider_fee_cents"], 100)
        self.assertFalse(receipt["access_granted"])
        self.assertFalse(receipt["wallet_credited"])

    def test_reject_unconfirmed_or_mismatched_payment(self):
        from decimal import Decimal
        for field, value in (("id","pay_other"), ("status","PENDING"),
                             ("status","REFUNDED"), ("deleted",True),
                             ("billingType","BOLETO"), ("customer","cus_other"),
                             ("externalReference","wrong"), ("value",19),
                             ("value",20.0), ("netValue",21), ("netValue",-1),
                             ("netValue",Decimal("19.001")), ("netValue",Decimal("NaN"))):
            with self.subTest(field=field,value=value), self.assertRaises(MacTransitionError):
                validate_mac_provider_payment(dict(self.payment, **{field:value}), self.order)

    def test_sandbox_order_is_rejected(self):
        with self.assertRaises(MacTransitionError):
            validate_mac_provider_payment(self.payment, dict(self.order, environment="sandbox"))


class FulfillmentPlanningTests(DeviceTransitionTests):
    def setUp(self):
        super().setUp()
        self.rows[1]["currency"] = "BRL"
        self.rows[2].update(gross_cents=2000, net_cents=1900, provider_fee_cents=100)
        self.account = dict(role="master_revenda", status="active")
        self.credits = dict(account_id="seller", balance=3, unlimited_until=None)
        self.pending = dict(order_id=self.rows[1]["order_id"])

    def fulfillment(self):
        return plan_mac_fulfillment(*self.rows, self.device, self.account,
                                    self.credits, self.pending, self.now)

    def test_combined_records(self):
        result = self.fulfillment()
        self.assertEqual(result["credit_wallet_update"], {"balance":2})
        self.assertEqual(result["credit_event"]["quantity"], 1)
        self.assertEqual(result["sale"]["cost_cents"], 250)
        self.assertEqual(result["sale"]["event_id"], result["request_id"])
        self.assertEqual(result["financial_evidence"]["net_cents"], 1900)
        self.assertEqual(result["device_update"]["expires_at"], self.now+365*86400)
        self.assertEqual(self.fulfillment()["request_id"], result["request_id"])
        self.assertEqual(self.credits["balance"], 3)

    def test_unlimited_seller(self):
        self.account["role"] = "chef_master"
        self.credits["balance"] = 0
        result = self.fulfillment()
        self.assertEqual(result["credit_wallet_update"], {})
        self.assertEqual(result["sale"]["cost_cents"], 0)

    def test_reject_unavailable_seller_and_invalid_credit(self):
        for row, field, value in ((self.account,"status","blocked"),
                                  (self.account,"source","hosted_panel_sandbox_login"),
                                  (self.account,"expires_at",self.now),
                                  (self.credits,"balance",0),
                                  (self.credits,"balance",True),
                                  (self.credits,"account_id","another"),
                                  (self.pending,"order_id","c"*64),
                                  (self.rows[2],"net_cents",2001),
                                  (self.rows[2],"provider_fee_cents",99)):
            with self.subTest(field=field,value=value):
                existed, old = field in row, row.get(field)
                row[field] = value
                try:
                    with self.assertRaises(MacTransitionError):
                        self.fulfillment()
                finally:
                    if existed:
                        row[field] = old
                    else:
                        del row[field]


class ProductionLookupTests(unittest.TestCase):
    def setUp(self):
        import os
        from unittest.mock import patch
        self.env = {"ASAAS_ENVIRONMENT":"production",
                    "IVEPLAY_ASAAS_PRODUCTION_MAC_READ":"yes",
                    "IVEPLAY_ASAAS_PRODUCTION_READ_KEY":"$aact_prod_test_not_a_secret"}
        self.environment = patch.dict(os.environ, self.env, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.network = patch("asaas_payment_reconciliation.urllib.request.build_opener")
        self.opener = self.network.start()
        self.addCleanup(self.network.stop)

    def test_disabled_or_wrong_environment_never_calls_network(self):
        import os
        from unittest.mock import patch
        from asaas_payment_reconciliation import retrieve_production_mac_payment, ReconciliationError
        for change in ({"ASAAS_ENVIRONMENT":"sandbox"},
                       {"IVEPLAY_ASAAS_PRODUCTION_MAC_READ":"no"},
                       {"IVEPLAY_ASAAS_PRODUCTION_READ_KEY":"$aact_hmlg_fake"},
                       {"FIRESTORE_EMULATOR_HOST":"localhost:8080"}):
            with self.subTest(change=change), patch.dict(os.environ,change), self.assertRaises(ReconciliationError):
                retrieve_production_mac_payment("pay_123")
        self.opener.assert_not_called()

    def test_reject_fixture_identifier_and_path(self):
        from asaas_payment_reconciliation import retrieve_production_mac_payment
        for ident in ("pay_fixture_123","pay_123/other"):
            with self.assertRaises(ValueError):
                retrieve_production_mac_payment(ident)
        self.opener.assert_not_called()

    def test_independent_lookup_and_normalization(self):
        from asaas_payment_reconciliation import verify_production_mac_order, NoRedirect
        order = records()[1]
        order.update(customer_id="cus_test", billing_type="PIX")
        response = self.opener.return_value.open.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = ('{"id":"pay_123","status":"RECEIVED","deleted":false,'
            '"billingType":"PIX","customer":"cus_test","externalReference":"'
            + order["external_reference"] + '","value":20.00,"netValue":19.00}').encode()
        validated, receipt = verify_production_mac_order(order)
        request = self.opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url,"https://api.asaas.com/v3/payments/pay_123")
        self.assertEqual(request.get_method(),"GET")
        self.assertIsInstance(self.opener.call_args.args[0],NoRedirect)
        self.assertEqual(receipt["net_cents"],1900)
        self.assertFalse(receipt["access_granted"])
        self.assertEqual(validated["payment_id"],"pay_123")

    def test_reject_unexpected_response(self):
        from asaas_payment_reconciliation import retrieve_production_mac_payment, ReconciliationError
        response = self.opener.return_value.open.return_value.__enter__.return_value
        response.status = 200
        for raw in (b'{"id":"pay_other"}',b'not json',b' '*131073):
            response.read.return_value = raw
            with self.assertRaises(ReconciliationError):
                retrieve_production_mac_payment("pay_123")


if __name__=="__main__":
    unittest.main()
