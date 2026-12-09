import unittest
from decimal import Decimal
from asaas_mac_checkout import verified_net_cents
from asaas_payment_reconciliation import ReconciliationError

class MacNetTests(unittest.TestCase):
    def setUp(self):
        self.binding={"customer_id":"cus_test","external_reference":"iveplay-mac-order","amount_cents":2000}
        self.payment={"id":"pay_test","customer":"cus_test","externalReference":"iveplay-mac-order","billingType":"PIX","status":"RECEIVED","deleted":False,"value":Decimal("20.00"),"netValue":Decimal("19.00")}
    def test_provider_net(self):
        self.assertEqual(verified_net_cents(self.payment,"pay_test",self.binding),{"gross_cents":2000,"net_cents":1900,"provider_fee_cents":100})
        self.payment["netValue"]=Decimal("18.01")
        self.assertEqual(verified_net_cents(self.payment,"pay_test",self.binding)["provider_fee_cents"],199)
    def test_invalid_or_unconfirmed(self):
        for change in ({"status":"PENDING"},{"netValue":None},{"netValue":Decimal("20.01")},{"netValue":Decimal("-1")},{"netValue":Decimal("19.001")},{"netValue":True},{"customer":"cus_other"},{"value":Decimal("19")}):
            with self.subTest(change=change):
                with self.assertRaises(ReconciliationError):
                    verified_net_cents({**self.payment,**change},"pay_test",self.binding)
