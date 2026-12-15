import unittest
from decimal import Decimal
from mac_commercial_order_draft import draft_commercial_order
from mac_commercial_pix_binding import reserve_pix, bind_pix
from mac_license_transition_preflight import MacTransitionError


class PixBindingTests(unittest.TestCase):
    def setUp(self):
        self.device = dict(owner_id="seller_test", blocked=False, app="pro",
                           license_kind="trial", mac="02:00:00:00:00:01",
                           key_hash="c"*64, expires_at=900, trial_started_at=100)
        self.order = draft_commercial_order(order_id="a"*64, installation_id="b"*32,
            device=self.device, seller_id="seller_test", customer_id="cus_test",
            plan_months=12, now=1000)
        self.pending = {"order_id": self.order["order_id"]}
        self.reservation = reserve_pix(self.order,self.device,self.pending,
            now=1001,due_date="2026-12-15")
        self.reserved = dict(self.order,**self.reservation["order_update"])
        self.payment = dict(id="pay_test",status="PENDING",deleted=False,billingType="PIX",
                            customer="cus_test",externalReference=self.order["external_reference"],
                            dueDate="2026-12-15",value=Decimal("20.00"))

    def bind(self, payment=None, index=None, order=None, device=None):
        return bind_pix(self.reserved if order is None else order,
            self.device if device is None else device,self.pending,
            self.payment if payment is None else payment,index,now=1002)

    def test_payload_and_reservation(self):
        self.assertEqual(self.reservation["provider_payload"]["value"],20)
        self.assertEqual(self.reservation["provider_payload"]["billingType"],"PIX")
        self.assertEqual(self.order["status"],"draft")
        self.assertEqual(self.reserved["status"],"charge_reserved")

    def test_duplicate_reservation_refused(self):
        with self.assertRaises(MacTransitionError):
            reserve_pix(self.reserved,self.device,self.pending,now=1002,due_date="2026-12-15")

    def test_bind_verified_payment(self):
        for status in ("PENDING","RECEIVED"):
            result=self.bind(dict(self.payment,status=status))
            self.assertEqual(result["order_update"]["status"],"payment_bound")
            self.assertEqual(result["payment_index"],self.pending)
            self.assertEqual(result["payment_id"],"pay_test")

    def test_wrong_provider_fields(self):
        for changes in (dict(value=Decimal("19.99")),dict(customer="cus_other"),
                        dict(externalReference="wrong"),dict(billingType="BOLETO"),
                        dict(deleted=True),dict(status="REFUNDED"),
                        dict(id="pay_fixture_fake"),dict(dueDate="2026-12-16")):
            with self.subTest(changes=changes), self.assertRaises(MacTransitionError):
                self.bind(dict(self.payment,**changes))

    def test_duplicate_index_refused(self):
        with self.assertRaises(MacTransitionError):
            self.bind(index=self.pending)

    def test_device_change_and_order_tampering_refused(self):
        with self.assertRaises(MacTransitionError):
            self.bind(device=dict(self.device,expires_at=1000))
        with self.assertRaises(MacTransitionError):
            self.bind(order=dict(self.reserved,amount_cents=5))

    def test_invalid_due_date(self):
        with self.assertRaises(MacTransitionError):
            reserve_pix(self.order,self.device,self.pending,now=1002,due_date="2026-02-30")


if __name__ == "__main__":
    unittest.main()
