import unittest
from unittest.mock import Mock,patch
from asaas_sandbox_payment_evidence import build_evidence,read_payment_status
from asaas_payment_reconciliation import ReconciliationError


class SandboxPaymentEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.binding={"environment":"sandbox","purpose":"panel_sale_test","seller_id":"founder",
                      "customer_id":"cus_test","amount_cents":500,"billing_type":"PIX",
                      "external_reference":"iveplay-sandbox-"+"a"*32}
        self.order={**self.binding,"status":"bound","payment_id":"pay_test"}
        self.db=Mock()
        self.record=None
        self.env={"ASAAS_ENVIRONMENT":"sandbox","IVEPLAY_ASAAS_RECONCILIATION":"yes",
                  "IVEPLAY_ASAAS_TEST_PIX_ENABLED":"yes"}
        def col(name):
            m=Mock()
            m.document.return_value.get.return_value.to_dict.side_effect=lambda: {
                "private_asaas_sandbox_bindings":self.binding,
                "private_asaas_test_charge_requests":self.order,
                "private_asaas_sandbox_payment_evidence":self.record}[name]
            return m
        self.db.collection.side_effect=col

    def test_evidence_never_grants_access_or_balance(self):
        out=build_evidence("pay_test",self.binding,self.order)
        self.assertEqual(out["request_id"],"a"*32)
        self.assertFalse(out["access_granted"])
        self.assertFalse(out["wallet_credited"])

    def test_order_mismatches_rejected(self):
        for change in ({"seller_id":"other"},{"customer_id":"cus_other"},{"amount_cents":501},
                       {"amount_cents":500.0},{"external_reference":"wrong"},{"billing_type":"BOLETO"},
                       {"payment_id":"pay_other"},{"status":"reserved"}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                build_evidence("pay_test",self.binding,{**self.order,**change})

    def test_disabled_before_database_access(self):
        with patch.dict("os.environ",{**self.env,"ASAAS_ENVIRONMENT":"production"},clear=True):
            with self.assertRaises(ReconciliationError):
                read_payment_status(self.db,seller_id="founder",payment_id="pay_test")
        self.db.collection.assert_not_called()

    def test_wrong_seller_before_provider_lookup(self):
        with patch.dict("os.environ",self.env,clear=True),patch("asaas_sandbox_payment_evidence.verify_received") as check:
            with self.assertRaises(ValueError):
                read_payment_status(self.db,seller_id="other",payment_id="pay_test")
            check.assert_not_called()

    def test_provider_and_webhook_reported_independently(self):
        with patch.dict("os.environ",self.env,clear=True),patch("asaas_sandbox_payment_evidence.verify_received",return_value=True) as check:
            first=read_payment_status(self.db,seller_id="founder",payment_id="pay_test")
            self.assertTrue(first["provider_confirmed"])
            self.assertFalse(first["webhook_recorded"])
            self.record={**build_evidence("pay_test",self.binding,self.order),"verified_at":123}
            second=read_payment_status(self.db,seller_id="founder",payment_id="pay_test")
            self.assertTrue(second["webhook_recorded"])
            self.assertFalse(second["access_granted"])
            check.return_value=False
            third=read_payment_status(self.db,seller_id="founder",payment_id="pay_test")
            self.assertFalse(third["provider_confirmed"])
            self.assertTrue(third["webhook_recorded"])
            self.assertFalse(third["wallet_credited"])
            self.db.transaction.assert_not_called()
