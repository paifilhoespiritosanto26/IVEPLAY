import unittest
from mp_finance import resolve, summary
from mp_orders import Unavailable


class Finance(unittest.TestCase):
    def setUp(self):
        self.p = dict(id=777, live_mode=True, collector_id=123, external_reference="ref",
                      currency_id="BRL", status="approved", status_detail="accredited",
                      transaction_amount="5.00", transaction_amount_refunded=0,
                      transaction_details={"net_received_amount":"4.87"})
        self.row = dict(payment_id="PAY1", seller_id="founder", environment="production",
                        currency="BRL", gross_cents=500, provider="mercadopago",plan_months=3,verified_at=1800000000)

    def amounts(self, **change):
        def call(path):
            self.assertEqual(path, "/v1/payments/777")
            return dict(self.p, **change)
        return resolve({"provider_payment_id":"777"},call,"123","ref",500)

    def test_actual_net(self):
        row=dict(self.row,**self.amounts())
        pending=dict(self.row,payment_id="PAY2",settlement="pending_reconciliation")
        report=summary([("PAY1",row),("PAY2",pending)],"founder")
        self.assertEqual((report["gross"],report["net"],report["deductions"],report["pending"]),(1000,487,13,1))
        self.assertRaises(Unavailable,summary,[("PAY1",row)],"other")
        self.assertRaises(Unavailable,summary,[("PAY1",row)]*2,"founder")
        self.assertRaises(Unavailable,summary,[("PAY1",dict(row,net_cents=500))],"founder")

    def test_review(self):
        for change in [dict(transaction_details={"net_received_amount":6}),dict(collector_id=222),
                       dict(external_reference="wrong"),dict(status="refunded"),dict(currency_id="USD"),
                       dict(live_mode=False),dict(transaction_amount_refunded=1),dict(transaction_amount=20)]:
            self.assertEqual(self.amounts(**change),{"settlement":"review"})

    def test_incomplete(self):
        def down(path):
            raise TimeoutError()
        for data in ({},{"provider_payment_id":"777"}):
            self.assertEqual(resolve(data,down,"123","ref",500),{"settlement":"pending_reconciliation"})
