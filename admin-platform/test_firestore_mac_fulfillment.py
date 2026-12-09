import os
import time
import unittest
import uuid
from google.cloud import firestore
from firestore_activation import ActivationError, fulfill_mac_sandbox_order
from firestore_devices import MAC_LICENSE_PLANS


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Emulator required")
class MacFulfillmentTests(unittest.TestCase):
    def setUp(self):
        self.client = firestore.Client(project="demo-mac-" + uuid.uuid4().hex[:12])
        self.seller = "seller1"
        self.device_id = "a" * 32
        self.order_id = "b" * 64
        self.payment_id = "pay_test"
        self.now = int(time.time())
        self.doc("accounts", "root").set({"role":"super_admin","status":"active","parent_id":None})
        self.doc("accounts", self.seller).set({"role":"master_revenda","status":"active","parent_id":"root"})
        self.doc("credit_wallets", self.seller).set({"balance":2})

    def doc(self, col, key):
        return self.client.collection(col).document(key)

    def fixture(self, months=12):
        days, amount = MAC_LICENSE_PLANS[months]
        device = {"owner_id":self.seller,"key_hash":"test_hash","app":"pro",
                  "mac":"02:00:00:00:00:01","expires_at":None,"blocked":False,"license_kind":"trial"}
        self.doc("installations", self.device_id).set(device)
        fields = {"seller_id":self.seller,"installation_id":self.device_id,
                  "plan_months":months,"duration_days":days,"amount_cents":amount,
                  "key_hash":device["key_hash"],"license_expires_at":None,"app":"pro",
                  "mac":device["mac"],"currency":"BRL","operation":"activation"}
        self.doc("activation_checkout_orders", self.order_id).set({
            **fields,"created_at":self.now-5,"expires_at":self.now+600,
            "status":"sandbox_charge_bound","access_granted":False,"payment_available":False})
        self.doc("activation_order_pending", self.device_id).set({"order_id":self.order_id})
        self.doc("private_asaas_mac_orders", self.order_id).set({
            **fields,"order_id":self.order_id,"payment_id":self.payment_id,
            "status":"bound","environment":"sandbox","billing_type":"PIX",
            "external_reference":"iveplay-mac-"+self.order_id})
        self.doc("private_asaas_mac_payment_ids", self.payment_id).set({"order_id":self.order_id})
        self.doc("private_asaas_mac_receipts", self.payment_id).set({
            "order_id":self.order_id,"payment_id":self.payment_id,"seller_id":self.seller,
            "installation_id":self.device_id,"plan_months":months,"duration_days":days,
            "gross_cents":amount,"net_cents":amount-100,"provider_fee_cents":100,
            "verified_at":self.now,"environment":"sandbox","access_granted":False,"wallet_credited":False})

    def fulfill(self):
        return fulfill_mac_sandbox_order(self.client,self.order_id)

    def balance(self):
        return self.doc("credit_wallets",self.seller).get().to_dict()["balance"]

    def assert_not_activated(self, balance=2):
        self.assertEqual(self.balance(),balance)
        self.assertEqual(self.doc("installations",self.device_id).get().to_dict()["license_kind"],"trial")
        self.assertEqual(self.doc("activation_checkout_orders",self.order_id).get().to_dict()["status"],"sandbox_charge_bound")

    def assert_plan(self, months):
        self.fixture(months)
        result=self.fulfill()
        self.assertTrue(result["ok"])
        self.assertGreaterEqual(result["expires_at"],self.now+MAC_LICENSE_PLANS[months][0]*86400)
        self.assertEqual(self.balance(),1)
        replay=self.fulfill()
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["expires_at"],result["expires_at"])
        self.assertEqual(self.balance(),1)
        order=self.doc("activation_checkout_orders",self.order_id).get().to_dict()
        self.assertEqual(order["status"],"fulfilled_simulation")
        self.assertFalse(order["access_granted"])
        self.assertFalse(self.doc("sim_wallets",self.seller).get().exists)

    def test_three_months_one_credit(self):
        self.assert_plan(3)

    def test_six_months_one_credit(self):
        self.assert_plan(6)

    def test_twelve_months_one_credit(self):
        self.assert_plan(12)

    def test_missing_receipt_does_not_activate(self):
        self.fixture()
        self.doc("private_asaas_mac_receipts",self.payment_id).delete()
        with self.assertRaises(ActivationError):
            self.fulfill()
        self.assert_not_activated()

    def test_insufficient_credits_does_not_activate(self):
        self.fixture()
        self.doc("credit_wallets",self.seller).update({"balance":0})
        with self.assertRaises(ActivationError):
            self.fulfill()
        self.assert_not_activated(0)

    def test_changed_license_does_not_activate(self):
        self.fixture()
        self.doc("installations",self.device_id).update({"key_hash":"changed"})
        with self.assertRaises(ActivationError):
            self.fulfill()
        self.assert_not_activated()

    def test_wrong_payment_index_does_not_activate(self):
        self.fixture()
        self.doc("private_asaas_mac_payment_ids",self.payment_id).update({"order_id":"c"*64})
        with self.assertRaises(ActivationError):
            self.fulfill()
        self.assert_not_activated()

    def test_credit_verified_wallet_after_fulfillment(self):
        from firestore_wallet_simulation import credit_fulfilled_mac_sandbox_order, reserve, settle
        self.fixture(3)
        self.fulfill()
        result=credit_fulfilled_mac_sandbox_order(self.client,self.order_id)
        self.assertEqual(result,{"credited":True,"replayed":False,"net_cents":400})
        replay=credit_fulfilled_mac_sandbox_order(self.client,self.order_id)
        self.assertEqual(replay,{"credited":False,"replayed":True,"net_cents":400})
        self.assertEqual(self.balance(),1)
        self.assertEqual(self.doc("sim_wallets",self.seller).get().to_dict()["available"],400)
        withdrawal=reserve(self.client,self.seller,"withdrawal",400)
        self.assertEqual((withdrawal["net"],withdrawal["fee"]),(388,12))
        settle(self.client,self.seller,"withdrawal",True)
        self.assertEqual(self.doc("sim_wallets","founder").get().to_dict()["available"],12)

    def test_wallet_rejects_unfulfilled_order(self):
        from firestore_wallet_simulation import credit_fulfilled_mac_sandbox_order
        self.fixture()
        with self.assertRaises(ValueError):
            credit_fulfilled_mac_sandbox_order(self.client,self.order_id)
        self.assertFalse(self.doc("sim_wallets",self.seller).get().exists)

    def test_wallet_rejects_wrong_net(self):
        from firestore_wallet_simulation import credit_fulfilled_mac_sandbox_order
        self.fixture()
        self.fulfill()
        self.doc("private_asaas_mac_receipts",self.payment_id).update({"net_cents":2000})
        with self.assertRaises(ValueError):
            credit_fulfilled_mac_sandbox_order(self.client,self.order_id)
        self.assertFalse(self.doc("sim_wallets",self.seller).get().exists)

    def test_wallet_rejects_conflicting_payment_deposit(self):
        from firestore_wallet_simulation import credit_fulfilled_mac_sandbox_order
        self.fixture()
        self.fulfill()
        self.doc("sim_sale_deposits",self.payment_id).set({"seller":"other","amount":1900,"environment":"simulation"})
        with self.assertRaises(ValueError):
            credit_fulfilled_mac_sandbox_order(self.client,self.order_id)
        self.assertFalse(self.doc("sim_wallets",self.seller).get().exists)

    def test_complete_checkout_and_replay(self):
        from firestore_wallet_simulation import complete_mac_sandbox_checkout
        self.fixture(6)
        first=complete_mac_sandbox_checkout(self.client,self.order_id)
        self.assertEqual(first["status"],"completed_simulation")
        self.assertEqual(first["net_cents"],900)
        self.assertFalse(first["access_granted"])
        self.assertFalse(first["real_funds_moved"])
        self.assertFalse(first["deposit_replayed"])
        again=complete_mac_sandbox_checkout(self.client,self.order_id)
        self.assertTrue(again["deposit_replayed"])
        self.assertEqual(self.balance(),1)
        self.assertEqual(self.doc("sim_wallets",self.seller).get().to_dict()["available"],900)

    def test_resume_after_wallet_failure_does_not_reactivate(self):
        from firestore_wallet_simulation import complete_mac_sandbox_checkout
        self.fixture()
        wallet=self.doc("sim_wallets",self.seller)
        wallet.set({"available":-1,"reserved":0})
        with self.assertRaises(ValueError):
            complete_mac_sandbox_checkout(self.client,self.order_id)
        self.assertEqual(self.balance(),1)
        expiry=self.doc("installations",self.device_id).get().to_dict()["expires_at"]
        wallet.set({"available":0,"reserved":0})
        result=complete_mac_sandbox_checkout(self.client,self.order_id)
        self.assertEqual(result["net_cents"],1900)
        self.assertEqual(self.balance(),1)
        self.assertEqual(self.doc("installations",self.device_id).get().to_dict()["expires_at"],expiry)
        self.assertEqual(wallet.get().to_dict()["available"],1900)

    def test_complete_checkout_without_receipt_refuses_mutations(self):
        from firestore_wallet_simulation import complete_mac_sandbox_checkout
        self.fixture()
        self.doc("private_asaas_mac_receipts",self.payment_id).delete()
        with self.assertRaises(ActivationError):
            complete_mac_sandbox_checkout(self.client,self.order_id)
        self.assert_not_activated()
        self.assertFalse(self.doc("sim_wallets",self.seller).get().exists)
