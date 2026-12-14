import unittest
from unittest.mock import Mock
from asaas_payment_reconciliation import ReconciliationError
from mac_commercial_checkout import CommercialPixCheckout
import test_mac_commercial_pix_qr as fixtures
from mac_license_transition_preflight import MacTransitionError


class CheckoutOrchestrationTests(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.PixQrTests()
        fixture.setUp()
        self.fixture = fixture
        self.repo = Mock()
        self.repo.reserve.return_value = {"test": "payload"}
        self.repo.read_bound.return_value = (fixture.order, fixture.device,
                                              fixture.pointer, fixture.pointer)
        self.create = Mock(return_value="pay_test")
        self.retrieve = Mock(return_value=fixture.payment)
        self.qr = Mock(return_value=fixture.qr)
        self.find = Mock(return_value='pay_test')
        self.checkout = CommercialPixCheckout(self.repo,clock=lambda:1003,
            create=self.create,retrieve=self.retrieve,qr=self.qr,find=self.find)
        self.args = ("a"*64,"b"*32,"c"*64)

    def test_charge_sequence(self):
        combined = Mock()
        for name, child in (("repo",self.repo),("create",self.create),("retrieve",self.retrieve)):
            combined.attach_mock(child,name)
        result = self.checkout.charge(*self.args)
        self.assertEqual([c[0] for c in combined.mock_calls],
                         ["repo.reserve","create","repo.record_provider_id","retrieve","repo.bind"])
        self.assertEqual(result["status"],"payment_bound")
        self.assertFalse(result["access_granted"])

    def test_duplicate_never_contacts_provider(self):
        self.repo.reserve.side_effect = MacTransitionError("Already reserved")
        with self.assertRaises(MacTransitionError):
            self.checkout.charge(*self.args)
        self.create.assert_not_called()

    def test_uncertain_charge_never_retries(self):
        self.create.side_effect = ReconciliationError("Uncertain")
        with self.assertRaises(ReconciliationError):
            self.checkout.charge(*self.args)
        self.create.assert_called_once()
        self.repo.bind.assert_not_called()

    def test_known_payment_id_saved_before_lookup_failure(self):
        self.retrieve.side_effect = ReconciliationError("Unavailable")
        with self.assertRaises(ReconciliationError):
            self.checkout.charge(*self.args)
        self.repo.record_provider_id.assert_called_once_with(*self.args,payment_id="pay_test")
        self.repo.bind.assert_not_called()

    def test_wrong_payment_never_bound(self):
        self.retrieve.return_value = dict(self.fixture.payment,id="pay_other")
        with self.assertRaises(ReconciliationError):
            self.checkout.charge(*self.args)
        self.repo.bind.assert_not_called()

    def test_qr_read_rechecks_order(self):
        result = self.checkout.read_qr(*self.args)
        self.assertEqual(result["payload"],self.fixture.qr["payload"])
        self.assertEqual(self.repo.read_bound.call_count,3)
        self.create.assert_not_called()

    def test_qr_refused_if_order_changes(self):
        before = self.repo.read_bound.return_value
        self.repo.read_bound.side_effect = [before,(dict(before[0],status="fulfilled"),*before[1:])]
        with self.assertRaises(ReconciliationError):
            self.checkout.read_qr(*self.args)

    def test_qr_refused_if_payment_received_during_lookup(self):
        self.retrieve.side_effect = [self.fixture.payment,dict(self.fixture.payment,status="RECEIVED")]
        with self.assertRaises(MacTransitionError):
            self.checkout.read_qr(*self.args)

    def test_recover_known_payment_without_new_charge(self):
        self.repo.read_reserved_candidate.return_value="pay_test"
        result=self.checkout.recover_known_charge(*self.args)
        self.assertEqual(result["status"],"payment_bound")
        self.assertFalse(result["access_granted"])
        self.create.assert_not_called()
        self.repo.reserve.assert_not_called()
        self.repo.bind.assert_called_once()

    def test_unknown_candidate_never_creates_or_retrieves(self):
        self.repo.read_reserved_candidate.side_effect=MacTransitionError("Unknown")
        with self.assertRaises(MacTransitionError):
            self.checkout.recover_known_charge(*self.args)
        self.create.assert_not_called()
        self.retrieve.assert_not_called()

    def test_wrong_recovered_payment_never_bound(self):
        self.repo.read_reserved_candidate.return_value="pay_test"
        self.retrieve.return_value={"id":"pay_other"}
        with self.assertRaises(ReconciliationError):
            self.checkout.recover_known_charge(*self.args)
        self.repo.bind.assert_not_called()
        self.create.assert_not_called()

    def test_missing_id_recovery_validates_before_recording(self):
        from unittest.mock import patch
        self.repo.read_reserved_candidate.return_value=None
        self.repo.read_reserved_reference.return_value=(self.fixture.order,self.fixture.device,self.fixture.pointer)
        with patch("mac_commercial_checkout.bind_pix") as verify:
            self.checkout.recover_known_charge(*self.args)
            verify.assert_called_once()
        self.find.assert_called_once_with(self.fixture.order)
        self.repo.record_provider_id.assert_called_once_with(*self.args,payment_id="pay_test")
        self.create.assert_not_called()

    def test_ambiguous_reference_never_records_or_charges(self):
        self.repo.read_reserved_candidate.return_value=None
        self.repo.read_reserved_reference.return_value=(self.fixture.order,self.fixture.device,self.fixture.pointer)
        self.find.side_effect=ReconciliationError("Ambiguous")
        with self.assertRaises(ReconciliationError):
            self.checkout.recover_known_charge(*self.args)
        self.repo.record_provider_id.assert_not_called()
        self.create.assert_not_called()

if __name__ == "__main__":
    unittest.main()
