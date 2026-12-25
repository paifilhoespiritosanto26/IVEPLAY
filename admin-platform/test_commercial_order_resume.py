import unittest
from unittest.mock import Mock,patch
from mac_commercial_checkout_repository import CommercialCheckoutRepository
from mac_commercial_order_draft import draft_commercial_order
from mac_license_transition_preflight import MacTransitionError

class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.db=Mock()
        self.tx=Mock()
        self.repo=CommercialCheckoutRepository(self.db)
        self.repo._run=lambda action:action(self.tx)
        self.ident="a"*32
        self.oid="b"*64
        self.device=dict(owner_id="seller",blocked=False,app="pro",license_kind="trial",
                         key_hash="c"*64,mac="02:01:02:03:04:05",expires_at=1500,trial_started_at=500)
        self.repo._device=Mock(return_value=self.device)
        self.repo._seller=Mock(return_value="seller")
        self.prior=draft_commercial_order(order_id=self.oid,installation_id=self.ident,
            device=self.device,seller_id="seller",customer_id="cus_test",plan_months=3,now=1000)
        owner=patch.dict("os.environ",IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="seller")
        owner.start()
        self.addCleanup(owner.stop)
        self.docs={}
        for col,key,row in (
            ("system","super_admin",{"account_id":"seller"}),
            ("commercial_mac_customers",self.ident,dict(installation_id=self.ident,seller_id="seller",environment="production",customer_id="cus_test")),
            ("commercial_mac_pending",self.ident,{"order_id":self.oid}),
            ("commercial_mac_orders",self.oid,self.prior),
            ("commercial_mac_payment_index","pay_test",{"order_id":self.oid}),
        ):
            doc=Mock()
            doc.get.return_value.to_dict.return_value=row
            self.docs[col,key]=doc
        p=patch("mac_commercial_checkout_repository.ref",side_effect=lambda client,col,key:self.docs[col,key])
        p.start()
        self.addCleanup(p.stop)

    def resume(self,months=3):
        return self.repo.stage(self.ident,"d"*43,months,now=1001)

    def test_draft_is_reused(self):
        self.assertEqual(self.resume(),dict(order_id=self.oid,plan_months=3,amount_cents=500,status="draft"))
        self.tx.create.assert_not_called()

    def test_reserved_never_creates_second_order(self):
        self.prior["status"]="charge_reserved"
        self.assertEqual(self.resume()["status"],"charge_reserved")
        self.tx.create.assert_not_called()

    def test_bound_payment_reused(self):
        self.prior.update(status="payment_bound",payment_id="pay_test")
        self.assertEqual(self.resume()["status"],"payment_bound")
        self.tx.create.assert_not_called()

    def test_wrong_plan_rejected(self):
        with self.assertRaises(MacTransitionError):
            self.resume(6)
        self.tx.create.assert_not_called()

    def test_wrong_index_rejected(self):
        self.prior.update(status="payment_bound",payment_id="pay_test")
        self.docs["commercial_mac_payment_index","pay_test"].get.return_value.to_dict.return_value={"order_id":"f"*64}
        with self.assertRaises(MacTransitionError):
            self.resume()

    def test_changed_device_rejected(self):
        self.device["key_hash"]="e"*64
        with self.assertRaises(MacTransitionError):
            self.resume()

    def test_other_seller_rejected(self):
        self.prior["seller_id"]="other"
        with self.assertRaises(MacTransitionError):
            self.resume()

    def test_fulfilled_pending_conflict_rejected(self):
        self.prior["status"]="fulfilled"
        with self.assertRaises(MacTransitionError):
            self.resume()

    def test_wrong_billing_owner_rejected(self):
        with patch.dict("os.environ",IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="different"):
            self.assertRaises(MacTransitionError,self.resume)
        self.tx.create.assert_not_called()
