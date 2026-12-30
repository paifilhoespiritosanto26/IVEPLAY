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
            snap=MagicMock(id=doc.get("id","mock"))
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

    def test_verified_portal_request_is_not_a_sale(self):
        from catalog_checkout import SOURCE
        pending=dict(self.pro,id="a",source=SOURCE,created_at=1720000000,license_kind="unknown")
        row=self.read([pending])[0]
        self.assertEqual(row["portal_requested_at"],pending["created_at"])
        self.assertIsNone(row["expires_at"])
        self.assertEqual(row["license_kind"],"unknown")
        for other in [dict(pending,source=None), dict(pending,created_at="bad"),
                      dict(pending,recovery_pending=True), dict(pending,license_kind="paid",expires_at=1)]:
            self.assertNotIn("portal_requested_at",self.read([other])[0])
        self.assertNotIn("portal_requested_at",self.read([pending,pending])[0])
        trial=dict(self.pro,id="a",license_kind="trial",expires_at=1720086400)
        self.assertEqual(self.read([pending],[trial])[0]["license_kind"],"trial")
        self.assertEqual(self.read([pending],[dict(trial,id="b")])[0]["license_kind"],"unknown")

    def test_invalid_licenses_are_never_classified_as_unactivated(self):
        for d in [dict(self.paid,expires_at=None),dict(self.pro,expires_at=100),
                  dict(self.pro,trial_started_at=100),dict(self.pro,license_kind="unexpected")]:
            self.assertEqual(self.read([d])[0]["license_kind"],"review")

    def test_diagnosis_order_and_receipt_scope(self):
        from founder_mac_view import _payment_check
        db=MagicMock()
        doc=db.collection.return_value.document.return_value
        read=doc.get.return_value.to_dict
        binding=dict(seller_id="F",installation_id="inst",app=self.pro["app"],mac=self.pro["mac"])
        def check(device):
            return _payment_check(db,"F","inst",device)
        for state,expected in [("bound","pending"),("reserved","started"),("closed","review")]:
            read.side_effect=[dict(reference="order"),dict(status=state,binding=binding)]
            self.assertEqual(check(self.pro),expected)
        read.side_effect=[dict(reference="order"),dict(status="bound",binding=dict(binding,seller_id="other"))]
        self.assertEqual(check(self.pro),"review")
        read.side_effect=None
        read.return_value=None
        receipt=MagicMock()
        db.collection.return_value.where.return_value.limit.return_value.stream.return_value=[receipt]
        data=dict(provider="mercadopago",environment="production",installation_id="inst",seller_id="F",
                  verified_at=1700000000,expires_at=self.paid["expires_at"])
        receipt.to_dict.return_value=data
        self.assertEqual(check(self.paid),"recorded")
        self.assertEqual(check(self.pro),"review")
        receipt.to_dict.return_value=dict(data,seller_id="other")
        self.assertEqual(check(self.paid),"none")

    def test_commercial_diagnosis_uses_only_owned_installation(self):
        from founder_mac_view import diagnose
        from unittest.mock import patch
        client_id="commercial:pro:"+self.pro["mac"]
        def prepare(record):
            col=self.db.collection.return_value
            col.document.return_value.get.return_value.to_dict.side_effect=[{"account_id":"F"},self.owner]
            snap=MagicMock(id="inst")
            snap.to_dict.return_value=record
            col.where.return_value.limit.return_value.stream.return_value=[snap]
        with patch("mac_commercial_client.create_commercial_client",return_value=self.db),patch("founder_mac_view._payment_check",return_value="pending") as check:
            prepare(dict(self.pro,owner_id="other"))
            self.assertIsNone(diagnose("F",[],client_id))
            check.assert_not_called()
            prepare(dict(self.pro,key_hash="private"))
            row=diagnose("F",[],client_id)
            self.assertEqual(row["payment"],"pending")
            self.assertNotIn("key_hash",row)
            check.side_effect=RuntimeError()
            prepare(self.pro)
            self.assertEqual(diagnose("F",[],client_id)["payment"],"unavailable")
