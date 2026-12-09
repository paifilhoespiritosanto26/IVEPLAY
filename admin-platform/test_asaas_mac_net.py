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


from unittest.mock import MagicMock, patch
from asaas_mac_checkout import record_mac_sandbox_receipt
from firestore_devices import MAC_LICENSE_PLANS

class MacReceiptTests(unittest.TestCase):
    def setUp(self):
        self.order_id = "a" * 64
        self.payment_id = "pay_test"
        duration, amount = MAC_LICENSE_PLANS[12]
        self.binding = {
            "order_id": self.order_id, "payment_id": self.payment_id,
            "environment": "sandbox", "status": "bound", "billing_type": "PIX",
            "customer_id": "cus_test", "external_reference": "iveplay-mac-" + self.order_id,
            "plan_months": 12, "duration_days": duration, "amount_cents": amount,
            "seller_id": "seller1", "installation_id": "installation1",
        }
        self.payment = {
            "id": self.payment_id, "status": "RECEIVED", "deleted": False,
            "billingType": "PIX", "customer": "cus_test",
            "externalReference": self.binding["external_reference"],
            "value": Decimal(amount) / 100, "netValue": Decimal(amount - 100) / 100,
        }
        self.client, self.tx = MagicMock(), MagicMock()
        self.client.transaction.return_value = self.tx
        self.docs = {}
        self.client.collection.side_effect = self.collection
        self.put("private_asaas_mac_orders", self.order_id, self.binding)
        self.put("activation_checkout_orders", self.order_id,
                 {**self.binding, "status": "sandbox_charge_bound"})
        self.put("private_asaas_mac_payment_ids", self.payment_id, {"order_id": self.order_id})
        self.receipt = self.put("private_asaas_mac_receipts", self.payment_id, None)
        for target, kwargs in [
            ("asaas_mac_checkout.configuration", {"return_value": ("unused", "cus_test")}),
            ("asaas_mac_checkout.retrieve_payment", {"side_effect": lambda _: self.payment}),
            ("asaas_mac_checkout.firestore.transactional", {"side_effect": lambda fn: fn}),
        ]:
            patcher = patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def collection(self, name):
        col = MagicMock()
        col.document.side_effect = lambda key: self.docs[(name, key)]
        return col

    def put(self, collection, key, value):
        doc = MagicMock()
        doc.get.return_value.to_dict.return_value = value
        self.docs[(collection, key)] = doc
        return doc

    def record(self):
        return record_mac_sandbox_receipt(self.client, order_id=self.order_id)

    def test_receipt_once_and_replay_never_credits_wallet(self):
        first = self.record()
        self.assertEqual(first["gross_cents"], 2000)
        self.assertEqual(first["net_cents"], 1900)
        self.assertEqual(first["provider_fee_cents"], 100)
        self.assertFalse(first["access_granted"])
        self.assertFalse(first["wallet_credited"])
        self.assertFalse(first["replayed"])
        self.tx.create.assert_called_once()
        ref, evidence = self.tx.create.call_args.args
        self.assertIs(ref, self.receipt)
        self.receipt.get.return_value.to_dict.return_value = evidence
        self.assertTrue(self.record()["replayed"])
        self.tx.create.assert_called_once()
        self.tx.update.assert_not_called()
        self.tx.set.assert_not_called()

    def test_rejects_pending_payment_without_write(self):
        self.payment["status"] = "PENDING"
        with self.assertRaises(ReconciliationError):
            self.record()
        self.tx.create.assert_not_called()

    def test_rejects_conflicting_payment_owner_without_write(self):
        self.put("private_asaas_mac_payment_ids", self.payment_id, {"order_id": "b" * 64})
        with self.assertRaises(ReconciliationError):
            self.record()
        self.tx.create.assert_not_called()

    def test_rejects_modified_receipt_without_second_write(self):
        self.record()
        evidence = self.tx.create.call_args.args[1]
        self.receipt.get.return_value.to_dict.return_value = {**evidence, "net_cents": 1}
        with self.assertRaises(ReconciliationError):
            self.record()
        self.tx.create.assert_called_once()

    def test_rejects_order_seller_mismatch_without_write(self):
        self.put("activation_checkout_orders", self.order_id,
                 {**self.binding, "status": "sandbox_charge_bound", "seller_id": "other"})
        with self.assertRaises(ReconciliationError):
            self.record()
        self.tx.create.assert_not_called()
