from datetime import date,datetime
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch
import founder_finance as f


class Finance(TestCase):
    def setUp(self):
        self.today=date(2026,12,20)
        stamp=int(datetime(2026,12,20,15,tzinfo=f.ZONE).timestamp())
        self.sales={app:dict(app=app,stamp=stamp,gross=500,expected_fee=79) for app in ("PRO","PREMIUM")}
        self.entries=[dict(id=app+kind,paymentId=app,type=kind,value=Decimal(value)) for app in self.sales
                      for kind,value in [("PAYMENT_RECEIVED","5"),("PAYMENT_FEE","-0.79"),("PAYMENT_MESSAGING_NOTIFICATION_FEE","-0.99")]]

    def test_totals(self):
        report=f.reconcile(self.sales,self.entries+[dict(paymentId="elsewhere")],self.today)
        self.assertEqual(report["totals"],dict(gross=1000,pix=158,messages=198,other=0,net=644))
        self.assertEqual(report["activation_days"][-1]["count"],2)
        self.assertEqual([r["net"] for r in report["entries"]],[322,322])

    def test_without_messaging(self):
        entries=[x for x in self.entries if "MESSAGING" not in x["type"]]
        self.assertEqual(f.reconcile(self.sales,entries,self.today)["totals"]["net"],842)

    def test_incomplete_or_repeated(self):
        for entries in (self.entries[1:],self.entries+[self.entries[0]],self.entries[:1]+self.entries[2:]):
            with self.assertRaises(ValueError):
                f.reconcile(self.sales,entries,self.today)

    @patch("founder_finance._key",return_value="offline")
    @patch("founder_finance._request")
    def test_limit_and_channels(self,get,key):
        fee=dict(type="FIXED",fixedFeeValue=Decimal("1.59"),percentageFee=None,
                 fixedFeeValueWithDiscount=Decimal("0.79"),discountExpiration="2099-03-13 00:00:00")
        profile=dict(id="cus_test",notificationDisabled=False)
        row=dict(enabled=True,emailEnabledForCustomer=False,smsEnabledForCustomer=False,whatsappEnabledForCustomer=False)
        def run(**changes):
            get.side_effect=[dict(payment=dict(pix=fee)),profile,dict(data=[dict(row,**changes)],totalCount=1,hasMore=False)]
            f.check_cost("cus_test")
        run()
        get.side_effect=[dict(payment=dict(pix=fee))]
        with self.assertRaises(ValueError):
            f.check_cost("cus_test","2099-03-13")
        for k in ("emailEnabledForCustomer","smsEnabledForCustomer","phoneCallEnabledForCustomer","whatsappEnabledForCustomer"):
            with self.assertRaises(ValueError):
                run(**{k:True})
        fee["fixedFeeValueWithDiscount"]=Decimal("0.80")
        with self.assertRaises(ValueError):
            run()
        fee["fixedFeeValueWithDiscount"]=Decimal("0.79")
        fee["discountExpiration"]="2020-01-01 00:00:00"
        with self.assertRaises(ValueError):
            run()
        self.assertTrue(all(len(call.args)==2 and not call.kwargs for call in get.call_args_list))

    def test_transient_statement_read(self):
        from urllib.error import HTTPError
        from unittest.mock import MagicMock
        reply=MagicMock()
        reply.__enter__.return_value.status=200
        reply.__enter__.return_value.read.return_value=b'{"data":[],"hasMore":false}'
        with patch("founder_finance._key",return_value="offline"), patch("urllib.request.build_opener") as opener:
            send=opener.return_value.open
            send.side_effect=[TimeoutError(),reply]
            self.assertEqual(list(f.statement(self.today,self.today)),[])
            self.assertEqual(send.call_count,2)
            self.assertTrue(all(x.args[0].method=="GET" for x in send.call_args_list))
            send.reset_mock()
            send.side_effect=HTTPError("offline",403,"denied",{},None)
            with self.assertRaises(f.ReconciliationError):
                list(f.statement(self.today,self.today))
            self.assertEqual(send.call_count,1)


    def test_independent_receipts(self):
        with patch.object(f,"_request") as request:
            data=f.receipt_summary(self.sales,self.today)
            request.assert_not_called()
        self.assertEqual((data["activations"],data["gross"],data["pix"]),(2,1000,158))
        self.assertEqual(data["activation_days"][-1]["count"],2)
        self.assertIsNone(data["activation_days"][-1]["margin_cents"])
        self.assertNotIn("net",data)

    def test_bad_receipt(self):
        self.sales["PRO"]["expected_fee"]=501
        with self.assertRaises(ValueError):
            f.receipt_summary(self.sales,self.today)


    def test_three_sales_and_two_notifications(self):
        self.sales["EXTRA"]=dict(self.sales["PRO"],gross=579)
        self.entries.extend([dict(id="credit",paymentId="EXTRA",type="PAYMENT_RECEIVED",value=Decimal("5.79")),
                             dict(id="fee",paymentId="EXTRA",type="PAYMENT_FEE",value=Decimal("-0.79"))])
        result=f.reconcile(self.sales,self.entries,self.today)
        self.assertEqual(result["activations"],3)
        self.assertEqual(result["totals"],dict(gross=1579,pix=237,messages=198,other=0,net=1144))

    def test_sync_isolation_and_failure(self):
        import founder_wallet_sync as sync
        from threading import Event
        import os,time
        gate=Event()
        with patch.dict(os.environ,IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="owner"), patch.object(sync,"_current",{}), \
                patch.object(sync,"founder_balance",side_effect=TimeoutError()), \
                patch.object(sync,"report",side_effect=lambda seller:gate.wait(2) and {"ok":True}) as report:
            with self.assertRaises(ValueError):
                sync.snapshot("different")
            self.assertIsNone(sync.snapshot("owner")["statement"])
            gate.set()
            for _ in range(100):
                data=sync.snapshot("owner")
                if data["statement"] and data["balance"]:
                    break
                time.sleep(.01)
            self.assertEqual(data["balance"],{"error":"timeout"})
            self.assertEqual(data["statement"],{"ok":True})
            report.assert_called_once_with("owner")
