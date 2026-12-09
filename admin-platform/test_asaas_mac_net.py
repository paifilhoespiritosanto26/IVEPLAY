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


class MacChargeRevalidationTests(unittest.TestCase):
    def setUp(self):
        import time
        self.order_id = "a" * 64
        self.installation_id = "b" * 32
        self.payment_id = "pay_test"
        self.device = {"owner_id":"seller1","key_hash":"device_hash","expires_at":None}
        self.quote = {"app":"pro","mac":"02:00:00:00:00:01","currency":"BRL",
                      "operation":"activation","amount_cents":2000,"duration_days":365,"plan_months":12}
        self.order = {**self.quote,"installation_id":self.installation_id,
                      "seller_id":"seller1","key_hash":"device_hash","license_expires_at":None,
                      "expires_at":int(time.time())+600,"access_granted":False,
                      "payment_available":False,"status":"staged"}
        self.pointer = {"order_id":self.order_id}
        self.client, self.tx = MagicMock(), MagicMock()
        self.client.transaction.return_value = self.tx
        self.docs = {}
        self.client.collection.side_effect = self.collection
        self.order_ref = self.doc("activation_checkout_orders",self.order_id,self.order)
        self.binding_ref = self.doc("private_asaas_mac_orders",self.order_id,None)
        self.pointer_ref = self.doc("activation_order_pending",self.installation_id,self.pointer)
        self.index_ref = self.doc("private_asaas_mac_payment_ids",self.payment_id,None)
        self.tx.create.side_effect = self.create
        self.tx.update.side_effect = self.update
        self.binding_ref.update.side_effect = lambda changes: self.update(self.binding_ref, changes)
        self.payment = {"id":self.payment_id,"status":"PENDING","deleted":False,"billingType":"PIX",
                        "customer":"cus_test","externalReference":"iveplay-mac-"+self.order_id,
                        "value":Decimal("20.00")}
        self.after_post = lambda: None
        opener = MagicMock()
        response = opener.open.return_value.__enter__.return_value
        response.status = 201
        response.read.return_value = b'{"id":"pay_test"}'
        self.opener = opener
        for target, kwargs in [
            ("asaas_mac_checkout.configuration",{"return_value":("unused","cus_test")}),
            ("asaas_mac_checkout.authenticated_device",{"side_effect":lambda *a: (None,self.device)}),
            ("asaas_mac_checkout._activation_quote_in_transaction",{"side_effect":lambda *a: self.quote}),
            ("asaas_mac_checkout.firestore.transactional",{"side_effect":lambda fn: fn}),
            ("asaas_mac_checkout.urllib.request.build_opener",{"return_value":opener}),
            ("asaas_mac_checkout.retrieve_payment",{"side_effect":self.retrieve}),
        ]:
            patcher = patch(target, **kwargs)
            patcher.start()
            self.addCleanup(patcher.stop)

    def collection(self,name):
        col=MagicMock()
        col.document.side_effect=lambda key:self.docs[(name,key)]
        return col

    def doc(self,name,key,value):
        doc=MagicMock()
        doc.get.return_value.to_dict.return_value=value
        self.docs[(name,key)]=doc
        return doc

    def create(self,doc,value):
        doc.get.return_value.to_dict.return_value=dict(value)

    def update(self,doc,changes):
        current=doc.get.return_value.to_dict.return_value or {}
        doc.get.return_value.to_dict.return_value={**current,**changes}

    def retrieve(self,payment_id):
        self.after_post()
        return self.payment

    def charge(self):
        from asaas_mac_checkout import create_mac_sandbox_charge
        return create_mac_sandbox_charge(self.client,order_id=self.order_id,
                                         installation_id=self.installation_id,device_key="test")

    def assert_unbound(self):
        self.assertIsNone(self.index_ref.get().to_dict())
        self.assertEqual(self.binding_ref.get().to_dict()["status"],"created_unbound")
        self.assertEqual(self.binding_ref.get().to_dict()["payment_id"],self.payment_id)
        self.assertFalse(self.order_ref.get().to_dict()["access_granted"])
        self.opener.open.assert_called_once()

    def test_unchanged_order_binds_once(self):
        result=self.charge()
        self.assertFalse(result["access_granted"])
        self.assertEqual(self.index_ref.get().to_dict(),{"order_id":self.order_id})
        self.assertEqual(self.binding_ref.get().to_dict()["status"],"bound")
        self.assertEqual(self.order_ref.get().to_dict()["status"],"sandbox_charge_bound")

    def test_changed_license_expiry_never_binds(self):
        self.after_post=lambda:self.device.update({"expires_at":12345})
        with self.assertRaises(ReconciliationError):
            self.charge()
        self.assert_unbound()

    def test_changed_seller_never_binds(self):
        self.after_post=lambda:self.device.update({"owner_id":"seller2"})
        with self.assertRaises(ReconciliationError):
            self.charge()
        self.assert_unbound()

    def test_changed_order_pointer_never_binds(self):
        self.after_post=lambda:self.pointer.update({"order_id":"c"*64})
        with self.assertRaises(ReconciliationError):
            self.charge()
        self.assert_unbound()

    def test_expired_order_never_binds_or_resends(self):
        self.after_post=lambda:self.update(self.order_ref,{"expires_at":1})
        with self.assertRaises(ReconciliationError):
            self.charge()
        self.assert_unbound()
        with self.assertRaises(ReconciliationError):
            self.charge()
        self.opener.open.assert_called_once()


    def test_browser_token_rechecked_after_post(self):
        from asaas_mac_checkout import create_mac_sandbox_charge
        from firestore_devices import DeviceError
        proof="T"*43
        with patch("firestore_devices.authenticated_checkout_session",side_effect=[
                (self.installation_id,None,self.device),DeviceError("Revoked checkout")]) as auth:
            with self.assertRaises(ReconciliationError):
                create_mac_sandbox_charge(self.client,order_id=self.order_id,checkout_token=proof)
            self.assertEqual(auth.call_count,2)
        self.assert_unbound()

    def test_browser_token_reserves_once_and_rejects_duplicate(self):
        from asaas_mac_checkout import create_mac_sandbox_charge
        with patch("firestore_devices.authenticated_checkout_session",return_value=(self.installation_id,None,self.device)):
            result=create_mac_sandbox_charge(self.client,order_id=self.order_id,checkout_token="T"*43)
            self.assertFalse(result["access_granted"])
            with self.assertRaises(ReconciliationError):
                create_mac_sandbox_charge(self.client,order_id=self.order_id,checkout_token="T"*43)
        self.assertEqual(self.binding_ref.get().to_dict()["status"],"bound")
        self.opener.open.assert_called_once()
