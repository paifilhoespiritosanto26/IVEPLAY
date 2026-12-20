from unittest import TestCase
from unittest.mock import MagicMock
from founder_mac_view import merge


class FounderView(TestCase):
    def setUp(self):
        self.db=MagicMock()
        self.owner=dict(id="F", source="commercial_bootstrap_v1", role="super_admin", status="active")
        self.pro=dict(app="pro", mac="02:00:00:00:00:AA", owner_id="F", blocked=False)
        self.paid=dict(self.pro, app="premium", license_kind="paid", expires_at=1800000000, key_hash="secret")

    def read(self, docs, private=()):
        col=self.db.collection.return_value
        col.document.return_value.get.return_value.to_dict.side_effect=[{"account_id":"F"},self.owner]
        items=[]
        for doc in docs:
            snap=MagicMock()
            snap.to_dict.return_value=doc
            items.append(snap)
        col.where.return_value.limit.return_value.stream.return_value=items
        return merge(self.db,"F",private)

    def test_dedup_and_scope(self):
        rows=self.read([self.pro,self.paid,dict(self.paid,app="original",owner_id="other"),
                        dict(self.paid,app="original",archived_at=1),dict(self.paid,app="ultra_hd",retired=True)],
                       [dict(self.pro,mac=self.pro["mac"].lower(),test_until=1770000000)])
        self.assertEqual(len(rows),2)
        pro,paid=rows
        self.assertEqual(pro["test_until"],1770000000)
        self.assertIsNone(pro["expires_at"])
        self.assertEqual(paid["expires_at"],1800000000)
        self.assertIsNone(paid["owner_id"])
        self.assertNotIn("key_hash",paid)
        self.assertEqual(paid["license_kind"],"paid")

    def test_wrong_source(self):
        self.owner["source"]="sandbox"
        with self.assertRaises(ValueError):
            self.read([self.paid])

    def test_review(self):
        for docs in [[self.paid,self.paid],[dict(self.paid,recovery_pending=True)]]:
            self.assertEqual(self.read(docs)[0]["license_kind"],"review")
        self.assertTrue(self.read([dict(self.paid,blocked=True)])[0]["blocked"])
