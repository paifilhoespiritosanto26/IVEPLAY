import os
import unittest
from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
from mac_commercial_pix_transport import find_reserved_pix
from asaas_payment_reconciliation import ReconciliationError

class ReferenceRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.oid="a"*64
        self.order=dict(order_id=self.oid,customer_id="cus_test",external_reference="iveplay-mac-"+self.oid,
                        status="charge_reserved",environment="production")
        self.row=dict(id="pay_test",customer="cus_test",externalReference=self.order["external_reference"])
        self.result=dict(hasMore=False,totalCount=1,data=[self.row])
        self.env={"IVEPLAY_COMMERCIAL_PIX_REFERENCE_RECOVERY_ENABLED":"yes"}
    def run_lookup(self,result):
        with patch.dict(os.environ,self.env,clear=True),patch("mac_commercial_pix_transport._key",return_value="test") as key,patch("mac_commercial_pix_transport._request",return_value=result) as request:
            value=find_reserved_pix(self.order)
            self.assertEqual(key.call_args.args,())
            self.assertEqual(request.call_args.kwargs,{})
            q=parse_qs(urlparse(request.call_args.args[0]).query)
            self.assertEqual(q["externalReference"],[self.order["external_reference"]])
            self.assertEqual(q["customer"],["cus_test"])
            return value
    def test_unique_exact_match(self):
        self.assertEqual(self.run_lookup(self.result),"pay_test")
    def test_empty_ambiguous_and_paginated_refused(self):
        for result in (dict(hasMore=False,totalCount=0,data=[]),dict(hasMore=False,totalCount=2,data=[self.row,self.row]),dict(self.result,hasMore=True)):
            with self.assertRaises(ReconciliationError):self.run_lookup(result)
    def test_mismatched_customer_or_reference_refused(self):
        for row in (dict(self.row,customer="cus_other"),dict(self.row,externalReference="other")):
            with self.assertRaises(ReconciliationError):self.run_lookup(dict(self.result,data=[row]))
    def test_disabled_does_not_contact_provider(self):
        with patch.dict(os.environ,{},clear=True),patch("mac_commercial_pix_transport._request") as request,self.assertRaises(ReconciliationError):
            find_reserved_pix(self.order)
        request.assert_not_called()


class ReferenceBindingIntegrationTests(unittest.TestCase):
    """Exercise the actual binding contract, without a provider or Firestore."""
    def setUp(self):
        from unittest.mock import Mock
        from test_mac_commercial_pix_qr import PixQrTests
        from mac_commercial_checkout import CommercialPixCheckout
        fixture = PixQrTests()
        fixture.setUp()
        self.fixture = fixture
        self.order = dict(fixture.order, status="charge_reserved")
        for key in ("payment_id", "bound_at"):
            self.order.pop(key)
        self.repo = Mock()
        self.repo.read_reserved_candidate.return_value = None
        self.repo.read_reserved_reference.return_value = (
            self.order, fixture.device, fixture.pointer)
        self.create = Mock(side_effect=AssertionError("Unexpected charge"))
        self.retrieve = Mock(return_value=fixture.payment)
        self.find = Mock(return_value="pay_test")
        self.checkout = CommercialPixCheckout(
            self.repo, clock=lambda: 1062, create=self.create,
            retrieve=self.retrieve, find=self.find)
        self.args = ("a"*64, "b"*32, "c"*64)

    def test_pending_and_received_bind_without_granting_access(self):
        for status in ("PENDING", "RECEIVED"):
            with self.subTest(status=status):
                self.repo.reset_mock()
                self.retrieve.return_value = dict(self.fixture.payment, status=status)
                result = self.checkout.recover_known_charge(*self.args)
                self.assertEqual(result["status"], "payment_bound")
                self.assertIs(result["access_granted"], False)
                self.repo.record_provider_id.assert_called_once_with(
                    *self.args, payment_id="pay_test")
                self.repo.bind.assert_called_once_with(
                    *self.args, payment=self.retrieve.return_value, now=1062)
                self.create.assert_not_called()

    def test_invalid_binding_never_persists_discovered_id(self):
        from decimal import Decimal
        from mac_license_transition_preflight import MacTransitionError
        for changes in (dict(value=Decimal("19.99")),
                        dict(dueDate="2026-12-16"), dict(deleted=True),
                        dict(billingType="BOLETO"), dict(status="REFUNDED"),
                        dict(customer="cus_other"), dict(externalReference="other")):
            with self.subTest(changes=changes):
                self.retrieve.return_value = dict(self.fixture.payment, **changes)
                with self.assertRaises(MacTransitionError):
                    self.checkout.recover_known_charge(*self.args)
                self.repo.record_provider_id.assert_not_called()
                self.repo.bind.assert_not_called()
                self.create.assert_not_called()

    def test_reservation_lookup_failure_never_calls_provider(self):
        from mac_license_transition_preflight import MacTransitionError
        self.repo.read_reserved_reference.side_effect = MacTransitionError("Reservation changed")
        with self.assertRaises(MacTransitionError):
            self.checkout.recover_known_charge(*self.args)
        self.find.assert_not_called()
        self.retrieve.assert_not_called()
        self.repo.record_provider_id.assert_not_called()
        self.create.assert_not_called()
