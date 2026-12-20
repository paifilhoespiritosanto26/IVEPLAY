from decimal import Decimal
import json
from unittest import TestCase
from unittest.mock import patch
from mac_commercial_order_draft import draft_commercial_order
from mac_commercial_pix_binding import reserve_pix,bind_pix
from mac_commercial_pix_transport import create_reserved_pix
from mac_license_transition_preflight import PIX_PRICING,validate_mac_provider_payment,MacTransitionError
from test_mac_commercial_pix_binding import PixBindingTests as Fixtures


class Price(TestCase):
    def test_new_prices(self):
        for months,base in [(3,500),(6,1000),(12,2000)]:
            with self.subTest(months=months):
                obj=Fixtures()
                obj.setUp()
                row=draft_commercial_order(order_id="a"*64,installation_id="b"*32,device=obj.device,
                      seller_id="seller_test",customer_id="cus_test",plan_months=months,now=1000,pricing_version=PIX_PRICING)
                result=reserve_pix(row,obj.device,obj.pending,now=1001,due_date="2026-12-15")
                payload=result["provider_payload"]
                with patch("mac_commercial_pix_transport._key",return_value="mock"),patch("mac_commercial_pix_transport._request",return_value={"id":"pay_test"}) as mock:
                    self.assertEqual(create_reserved_pix(payload),"pay_test")
                    value=json.loads(json.dumps(mock.call_args.kwargs["payload"]),parse_float=Decimal)["value"]
                self.assertEqual(value*100,base+79)
                payment=dict(obj.payment,value=value,status="RECEIVED",netValue=Decimal(base)/100)
                row.update(result["order_update"])
                row.update(bind_pix(row,obj.device,obj.pending,payment,None,now=1002)["order_update"])
                _,receipt=validate_mac_provider_payment(payment,row)
                self.assertEqual(receipt["provider_fee_cents"],79)
                self.assertEqual(receipt["net_cents"],base)
                with self.assertRaises(MacTransitionError):
                    validate_mac_provider_payment(dict(payment,value=value-Decimal("0.79")),row)
                with self.assertRaises(MacTransitionError):
                    validate_mac_provider_payment(payment,dict(row,pricing_version=None))
