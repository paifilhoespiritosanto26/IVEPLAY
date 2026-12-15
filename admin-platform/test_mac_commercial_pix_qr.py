import base64
import unittest
from decimal import Decimal
from mac_commercial_order_draft import draft_commercial_order
from mac_commercial_pix_binding import reserve_pix, bind_pix
from mac_commercial_pix_qr import format_pix_qr
from mac_license_transition_preflight import MacTransitionError


class PixQrTests(unittest.TestCase):
    def setUp(self):
        self.device = dict(owner_id="seller_test", blocked=False, app="pro",
                           license_kind="trial", mac="02:00:00:00:00:01",
                           key_hash="c"*64, expires_at=900, trial_started_at=100)
        draft = draft_commercial_order(order_id="a"*64, installation_id="b"*32,
            device=self.device, seller_id="seller_test", customer_id="cus_test",
            plan_months=12, now=1000)
        self.pointer = {"order_id": draft["order_id"]}
        reserved = dict(draft, **reserve_pix(draft,self.device,self.pointer,
            now=1001,due_date="2026-12-15")["order_update"])
        self.payment = dict(id="pay_test", status="PENDING", deleted=False, billingType="PIX",
                            customer="cus_test", externalReference=draft["external_reference"],
                            dueDate="2026-12-15", value=Decimal("20.00"))
        self.order = dict(reserved, **bind_pix(reserved,self.device,self.pointer,
            self.payment,None,now=1002)["order_update"])
        # Synthetic PNG signature, not an actual payable QR.
        self.qr = dict(encodedImage=base64.b64encode(bytes.fromhex("89504e470d0a1a0a")).decode(),
                       payload="000201TEST_ONLY", expirationDate="2026-12-15T12:00:00-03:00")

    def format(self, payment=None, qr=None, index=None, order=None, device=None):
        return format_pix_qr(self.order if order is None else order,
            self.device if device is None else device,self.pointer,
            self.pointer if index is None else index,
            self.payment if payment is None else payment,
            self.qr if qr is None else qr,now=1003)

    def test_pending_qr_and_copy(self):
        result = self.format()
        self.assertEqual(result["payload"],self.qr["payload"])
        self.assertEqual(result["encodedImage"],self.qr["encodedImage"])
        self.assertEqual(result["amount_cents"],2000)
        self.assertFalse(result["access_granted"])

    def test_reject_other_payment(self):
        for changes in (dict(id="pay_other"),dict(value=Decimal("19.99")),
                        dict(customer="cus_other"),dict(externalReference="other"),
                        dict(status="RECEIVED"),dict(billingType="BOLETO"),dict(deleted=True)):
            with self.subTest(changes=changes), self.assertRaises(MacTransitionError):
                self.format(payment=dict(self.payment,**changes))

    def test_reject_wrong_index_or_device(self):
        with self.assertRaises(MacTransitionError):
            self.format(index={"order_id":"d"*64})
        with self.assertRaises(MacTransitionError):
            self.format(device=dict(self.device,blocked=True))

    def test_reject_invalid_qr(self):
        for changes in (dict(encodedImage="not-base64"),dict(encodedImage="YWJj"),
                        dict(payload="invalid"),dict(payload="000201\nTEST"),
                        dict(expirationDate="bad"),dict(expirationDate="1970-01-01T00:00:00Z")):
            with self.subTest(changes=changes), self.assertRaises(MacTransitionError):
                self.format(qr=dict(self.qr,**changes))

    def test_reject_unbound_order(self):
        with self.assertRaises(MacTransitionError):
            self.format(order=dict(self.order,status="charge_reserved"))

if __name__ == "__main__":
    unittest.main()
