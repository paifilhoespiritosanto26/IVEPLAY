"""In-memory transaction execution tests; no Firebase or external calls.

These verify atomic write ordering, rollback on validation errors, and replay
rejection with the real transaction adapter under a disposable-emulator guard.
"""
import copy
import os
import sys
import types
import unittest
from unittest.mock import patch

if "google.cloud.firestore" not in sys.modules:
    google = types.ModuleType("google")
    google.__path__ = []
    cloud = types.ModuleType("google.cloud")
    cloud.__path__ = []
    firestore = types.ModuleType("google.cloud.firestore")
    firestore.transactional = lambda fn: fn
    sys.modules.setdefault("google", google)
    sys.modules.setdefault("google.cloud", cloud)
    sys.modules.setdefault("google.cloud.firestore", firestore)

from mac_pix_payment_validation import MacPaymentValidationError
from mac_pix_emulator_atomic_fulfillment import fulfill_mac_pix_emulator_only

OID, IID, PID = "a"*64, "b"*32, "pay_123"


class Snapshot:
    def __init__(self, data):
        self.data = copy.deepcopy(data)
    def to_dict(self):
        return copy.deepcopy(self.data)


class Ref:
    def __init__(self, client, collection, key):
        self.client, self.collection, self.key = client, collection, key
    def get(self, transaction=None):
        return Snapshot(self.client.data.get((self.collection, self.key)))


class Collection:
    def __init__(self, client, name):
        self.client, self.name = client, name
    def document(self, key):
        return Ref(self.client, self.name, key)


class Transaction:
    def __init__(self, client):
        self.client = client
        self.pending = []
    def update(self, ref, value):
        self.pending.append(("update", ref.collection, ref.key, copy.deepcopy(value)))
    def create(self, ref, value):
        self.pending.append(("create", ref.collection, ref.key, copy.deepcopy(value)))
    def commit(self):
        result = copy.deepcopy(self.client.data)
        for op, collection, key, value in self.pending:
            index = (collection, key)
            if op == "create" and index in result:
                raise ValueError("Document already exists")
            if op == "update" and index not in result:
                raise ValueError("Document missing")
            result[index] = {**result.get(index, {}), **value}
        self.client.data = result


class Client:
    project = "demo-mac-pix"
    def __init__(self):
        order = dict(order_id=OID, seller_id="seller1", installation_id=IID,
                     environment="production", status="bound", amount_cents=2000,
                     plan_months=12, duration_days=365, operation="activation", app="pro",
                     mac="AA:BB:CC", key_hash="key", license_expires_at=100)
        binding = dict(order, payment_id=PID, billing_type="PIX", currency="BRL",
                       external_reference="iveplay-mac-" + OID)
        self.data = {
            ("activation_checkout_orders", OID): order,
            ("private_asaas_mac_orders", OID): binding,
            ("private_asaas_mac_payment_ids", PID): {"order_id": OID},
            ("installations", IID): dict(owner_id="seller1", app="pro",
                                         mac="AA:BB:CC", key_hash="key",
                                         expires_at=100, license_kind="trial"),
            ("credit_wallets", "seller1"): {"balance": 2},
            ("accounts", "seller1"): {"role": "master_revenda", "status": "active", "blocked": False},
        }
    def collection(self, name):
        return Collection(self, name)
    def transaction(self):
        return Transaction(self)


class AtomicExecutionTests(unittest.TestCase):
    def setUp(self):
        self.client = Client()
        self.receipt = dict(environment="production", verified=True,
                            order_id=OID, payment_id=PID, seller_id="seller1",
                            installation_id=IID, amount_cents=2000)
        self.env = patch.dict(os.environ, {"FIRESTORE_EMULATOR_HOST": "127.0.0.1:8080"})

    def execute(self):
        tx = self.client.transaction()
        def transactional(fn):
            def wrapper(*args):
                result = fn(tx)
                tx.commit()
                return result
            return wrapper
        with self.env, patch("mac_pix_emulator_atomic_fulfillment.firestore.transactional",
                             transactional):
            return fulfill_mac_pix_emulator_only(
                self.client, receipt=self.receipt, account_eligible=True, now=200)

    def test_exactly_one_debit_and_license_extension(self):
        result = self.execute()
        self.assertTrue(result["ok"])
        self.assertEqual(self.client.data[("credit_wallets", "seller1")]["balance"], 1)
        self.assertEqual(self.client.data[("installations", IID)]["expires_at"],
                         200 + 365*86400)
        self.assertEqual(self.client.data[("activation_checkout_orders", OID)]["status"],
                         "fulfilled")
        self.assertEqual(self.client.data[("mac_pix_fulfillment_events", PID)]["payment_id"],
                         PID)

    def test_unprivileged_account_cannot_debit_or_activate(self):
        self.client.data[("accounts", "seller1")]["role"] = "visitor"
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_missing_account_cannot_debit_or_activate(self):
        self.client.data.pop(("accounts", "seller1"))
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_suspended_account_cannot_debit_or_activate(self):
        self.client.data[("accounts", "seller1")]["status"] = "suspended"
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_duplicate_payment_cannot_debit_twice(self):
        self.execute()
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_insufficient_balance_rolls_back_all_writes(self):
        self.client.data[("credit_wallets", "seller1")]["balance"] = 0
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_blocked_device_cannot_activate(self):
        self.client.data[("installations", IID)]["blocked"] = True
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_wrong_payment_index_cannot_activate(self):
        self.client.data[("private_asaas_mac_payment_ids", PID)]["order_id"] = "c"*64
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_unlimited_wallet_does_not_debit(self):
        self.client.data[("accounts", "seller1")]["role"] = "chef_master"
        self.client.data[("credit_wallets", "seller1")] = {"balance": 0}
        self.execute()
        self.assertEqual(self.client.data[("credit_wallets", "seller1")]["balance"], 0)

    def test_seller_blocked_in_transaction_rolls_back(self):
        self.client.data[("accounts", "seller1")]["blocked"] = True
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)

    def test_inactive_seller_rolls_back(self):
        before = copy.deepcopy(self.client.data)
        tx = self.client.transaction()
        def transactional(fn):
            def wrapper(*args):
                result = fn(tx)
                tx.commit()
                return result
            return wrapper
        with self.env, patch("mac_pix_emulator_atomic_fulfillment.firestore.transactional", transactional):
            with self.assertRaises(MacPaymentValidationError):
                fulfill_mac_pix_emulator_only(
                    self.client, receipt=self.receipt, account_eligible=False, now=200)
        self.assertEqual(self.client.data, before)

    def test_device_changed_rolls_back_all_writes(self):
        self.client.data[("installations", IID)]["mac"] = "WRONG"
        before = copy.deepcopy(self.client.data)
        with self.assertRaises(MacPaymentValidationError):
            self.execute()
        self.assertEqual(self.client.data, before)


if __name__ == "__main__":
    unittest.main()
