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
