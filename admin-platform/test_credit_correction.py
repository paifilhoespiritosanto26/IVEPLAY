"""Run without network, Firebase or payment credentials."""
import unittest
from types import SimpleNamespace
from credit_correction import apply, CorrectionDenied


class Memory:
    def __init__(self, rows, path=""):
        self.rows, self.path = rows, path

    def collection(self, key):
        return Memory(self.rows, self.path + "/" + key)

    document = collection

    def get(self, transaction):
        return self

    def to_dict(self):
        return self.rows.get(self.path)

    def where(self, field, op, value):
        self.filter = (field, value)
        return self

    def limit(self, count):
        self.count = count
        return self

    def stream(self, transaction):
        field, value = self.filter
        return [SimpleNamespace(id=k.split("/")[-1], to_dict=v.copy)
                for k,v in self.rows.items() if k.startswith(self.path + "/")
                and v.get(field)==value][:self.count]

    def update(self, doc, values):
        self.rows[doc.path].update(values)

    def create(self, doc, values):
        assert doc.path not in self.rows
        self.rows[doc.path] = values


class Returns(unittest.TestCase):
    def setUp(self):
        self.actor = dict(role="super_admin")
        self.child = dict(role="master_revenda", parent_id="s", status="blocked")
        self.event = dict(action="transfer", quantity=5, actor_id="s", source_id="s",
                          destination_id="t", created_at=1)
        self.data = dict(target_id="t", request_id="r"*32, transfer_id="a"*32,
                         quantity=5, returned=0)
        self.rows = {"/accounts/t": self.child, "/credit_wallets/t": dict(balance=5),
                     "/credit_wallets/s": dict(balance=2), "/credit_events/"+"a"*32:self.event}
        self.db = Memory(self.rows)

    def call(self, **changes):
        return apply(self.db, self.db, "s", self.actor, "t", {**self.data, **changes})

    def test_blocked_legacy_founder(self):
        self.assertEqual(apply(self.db, self.db, "s", self.actor, "t")["transfers"][0]["available"], 5)
        self.assertFalse(self.call()["refunded"])
        self.assertEqual(self.rows["/credit_wallets/t"]["balance"], 0)
        self.assertEqual(self.rows["/credit_wallets/s"]["balance"], 2)
        self.assertEqual(self.child["status"], "blocked")
        self.assertTrue(self.call()["replayed"])
        self.assertRaises(CorrectionDenied, self.call, quantity=1)

    def test_debited_partial(self):
        self.actor["role"]="ultra_master"
        self.event["source_debited"]=True
        self.call(quantity=2)
        self.assertRaises(CorrectionDenied, self.call, quantity=2, request_id="b"*32)
        self.call(quantity=3, returned=2, request_id="c"*32)
        self.assertEqual(self.rows["/credit_wallets/s"]["balance"], 7)
        self.assertEqual(self.rows["/credit_wallets/t"]["balance"], 0)

    def test_spent(self):
        self.rows["/credit_wallets/t"]["balance"]=1
        self.assertRaises(CorrectionDenied, self.call)
        self.call(quantity=1)

    def test_inputs(self):
        for qty in (True, 0, -1, 1.5, "2", 6):
            self.assertRaises(CorrectionDenied, self.call, quantity=qty)

    def test_other_seller(self):
        self.child["parent_id"]="other"
        self.assertRaises(CorrectionDenied, self.call)
        self.child["parent_id"]="s"
        self.event["actor_id"]="other"
        self.assertRaises(CorrectionDenied, self.call)

    def test_legacy_unknown_source(self):
        self.actor["role"]="ultra_master"
        self.assertRaises(CorrectionDenied, self.call)

    def test_other_lot_excluded(self):
        self.rows["/credit_events/"+"c"*32] = dict(self.event, actor_id="other", source_id="other", created_at=2)
        self.assertRaises(CorrectionDenied, self.call)

    def test_unlimited(self):
        self.actor["role"]="ultra_master"
        self.event["source_debited"]=False
        self.assertFalse(self.call()["refunded"])
        self.assertEqual(self.rows["/credit_wallets/s"]["balance"], 2)
