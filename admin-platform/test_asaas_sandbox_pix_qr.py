import base64
import json
import unittest
from decimal import Decimal
from unittest.mock import Mock, patch
from asaas_sandbox_pix_qr import get_bound_pix_qr
from asaas_payment_reconciliation import ReconciliationError


class SandboxPixQrTests(unittest.TestCase):
    def setUp(self):
        self.env = {"ASAAS_ENVIRONMENT":"sandbox","ASAAS_API_KEY":"$aact_hmlg_test",
                    "IVEPLAY_ASAAS_RECONCILIATION":"yes","IVEPLAY_ASAAS_TEST_PIX_ENABLED":"yes"}
        self.db = Mock()
        self.binding = {"environment":"sandbox","purpose":"panel_sale_test","seller_id":"founder",
                        "billing_type":"PIX","amount_cents":500,"customer_id":"cus_test",
                        "external_reference":"iveplay-sandbox-"+"a"*32}
        self.db.collection.return_value.document.return_value.get.return_value.to_dict.return_value = self.binding
        self.payment = {"status":"PENDING","deleted":False,"billingType":"PIX",
                        "customer":"cus_test","externalReference":self.binding["external_reference"],
                        "value":Decimal("5.00")}
        self.qr = {"encodedImage":base64.b64encode(b"\x89PNG\r\n\x1a\n").decode(),
                   "payload":"TEST-SANDBOX-ONLY","expirationDate":"2026-12-31 23:59:59"}

    def lookup(self):
        return get_bound_pix_qr(self.db,seller_id="founder",payment_id="pay_test")

    def test_disabled_and_production(self):
        for change in ({"ASAAS_ENVIRONMENT":"production"},{"IVEPLAY_ASAAS_TEST_PIX_ENABLED":"no"},
                       {"ASAAS_API_KEY":"production-key"},{"IVEPLAY_ASAAS_RECONCILIATION":"no"}):
            with self.subTest(change=change), patch.dict("os.environ",{**self.env,**change},clear=True):
                with self.assertRaises(ReconciliationError):
                    self.lookup()
        self.db.collection.assert_not_called()

    def test_invalid_payment_id(self):
        with patch.dict("os.environ",self.env,clear=True):
            for bad in ("../pay_test","",None,"pay_a/b"):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    get_bound_pix_qr(self.db,seller_id="founder",payment_id=bad)
        self.db.collection.assert_not_called()

    def test_binding_mismatch_before_network(self):
        original = dict(self.binding)
        with patch.dict("os.environ",self.env,clear=True), patch("asaas_sandbox_pix_qr.retrieve_payment") as lookup:
            for change in ({"seller_id":"other"},{"billing_type":"BOLETO"},{"amount_cents":True},
                           {"external_reference":"wrong"},{"environment":"production"},{"purpose":"other"}):
                with self.subTest(change=change), self.assertRaises(ReconciliationError):
                    self.binding.clear()
                    self.binding.update({**original,**change})
                    self.lookup()
            lookup.assert_not_called()

    def test_payment_mismatch_before_qr_lookup(self):
        with patch.dict("os.environ",self.env,clear=True), patch("asaas_sandbox_pix_qr.urllib.request.build_opener") as opener:
            for change in ({"status":"RECEIVED"},{"deleted":True},{"billingType":"BOLETO"},
                           {"customer":"cus_other"},{"externalReference":"wrong"},{"value":Decimal("4.99")}):
                with self.subTest(change=change), patch("asaas_sandbox_pix_qr.retrieve_payment",return_value={**self.payment,**change}):
                    with self.assertRaises(ReconciliationError):
                        self.lookup()
            opener.assert_not_called()

    def test_success_and_malformed_responses(self):
        with patch.dict("os.environ",self.env,clear=True), patch("asaas_sandbox_pix_qr.retrieve_payment",return_value=self.payment), patch("asaas_sandbox_pix_qr.urllib.request.build_opener") as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 200
            response.read.return_value = json.dumps(self.qr).encode()
            result = self.lookup()
            self.assertEqual(result["environment"],"sandbox")
            self.assertEqual(result["amount_cents"],500)
            self.assertEqual(result["payload"],self.qr["payload"])
            request = opener.return_value.open.call_args.args[0]
            self.assertEqual(request.full_url,"https://api-sandbox.asaas.com/v3/payments/pay_test/pixQrCode")
            self.assertEqual(request.get_method(),"GET")
            for change in ({"encodedImage":"not-base64"},{"payload":""},{"expirationDate":None},
                           {"payload":"bad\nvalue"},{"encodedImage":base64.b64encode(b"not png").decode()}):
                with self.subTest(change=change), self.assertRaises(ReconciliationError):
                    response.read.return_value = json.dumps({**self.qr,**change}).encode()
                    self.lookup()
        self.db.transaction.assert_not_called()


class MacSandboxPixQrTests(unittest.TestCase):
    def setUp(self):
        import time
        self.order_id="a"*64
        self.device_id="b"*32
        self.payment_id="pay_test"
        self.device={"owner_id":"seller1","key_hash":"hash","expires_at":None}
        self.quote={"app":"pro","mac":"02:00:00:00:00:01","currency":"BRL","operation":"activation",
                    "amount_cents":500,"duration_days":90,"plan_months":3}
        common={**self.quote,"installation_id":self.device_id,"seller_id":"seller1",
                "key_hash":"hash","license_expires_at":None}
        self.binding={**common,"order_id":self.order_id,"payment_id":self.payment_id,
                      "status":"bound","environment":"sandbox","billing_type":"PIX",
                      "customer_id":"cus_test","external_reference":"iveplay-mac-"+self.order_id}
        self.order={**common,"status":"sandbox_charge_bound","access_granted":False,
                    "payment_available":False,"expires_at":int(time.time())+600}
        self.pointer={"order_id":self.order_id}
        self.index={"order_id":self.order_id}
        self.rows={"private_asaas_mac_orders":self.binding,"activation_checkout_orders":self.order,
                   "activation_order_pending":self.pointer,"private_asaas_mac_payment_ids":self.index}
        self.db=Mock()
        self.db.collection.side_effect=self.collection
        self.payment={"id":self.payment_id,"status":"PENDING","deleted":False,"billingType":"PIX",
                      "customer":"cus_test","externalReference":self.binding["external_reference"],
                      "value":Decimal("5.00")}
        self.qr={"environment":"sandbox","payment_id":self.payment_id,"amount_cents":500,
                 "encodedImage":"fixture","payload":"TEST","expirationDate":"fixture"}
        for target,kwargs in [
            ("asaas_mac_checkout.configuration",{"return_value":("test","cus_test")}),
            ("google.cloud.firestore.transactional",{"side_effect":lambda fn:fn}),
            ("firestore_devices.authenticated_device",{"side_effect":lambda *a:(None,self.device)}),
            ("firestore_devices._activation_quote_in_transaction",{"side_effect":lambda *a:self.quote}),
            ("asaas_sandbox_pix_qr.retrieve_payment",{"side_effect":lambda *a:self.payment}),
            ("asaas_sandbox_pix_qr._retrieve_qr",{"return_value":self.qr}),
        ]:
            patcher=patch(target,**kwargs)
            mock=patcher.start()
            self.addCleanup(patcher.stop)
            if target.endswith("._retrieve_qr"):
                self.read_qr=mock
            if target.endswith(".retrieve_payment"):
                self.read_payment=mock

    def collection(self,name):
        col=Mock()
        col.document.return_value.get.return_value.to_dict.side_effect=lambda:dict(self.rows[name])
        return col

    def lookup(self):
        from asaas_sandbox_pix_qr import get_mac_sandbox_pix_qr
        return get_mac_sandbox_pix_qr(self.db,order_id=self.order_id,installation_id=self.device_id,device_key="test")

    def test_valid_qr_is_read_only(self):
        result=self.lookup()
        self.assertEqual(result["order_id"],self.order_id)
        self.assertFalse(result["access_granted"])
        self.assertFalse(result["wallet_credited"])
        self.read_qr.assert_called_once_with("test",self.payment_id,500)
        self.assertEqual(self.db.transaction.call_count,2)
        self.db.transaction.return_value.update.assert_not_called()
        self.db.transaction.return_value.create.assert_not_called()

    def test_wrong_seller_rejected_before_provider(self):
        self.device["owner_id"]="other"
        with self.assertRaises(ReconciliationError):
            self.lookup()
        self.read_payment.assert_not_called()
        self.read_qr.assert_not_called()

    def test_expired_order_rejected_before_provider(self):
        self.order["expires_at"]=1
        with self.assertRaises(ReconciliationError):
            self.lookup()
        self.read_payment.assert_not_called()

    def test_received_payment_does_not_return_qr(self):
        self.payment["status"]="RECEIVED"
        with self.assertRaises(ReconciliationError):
            self.lookup()
        self.read_qr.assert_not_called()

    def test_changed_order_after_provider_request_rejected(self):
        def changed(*args):
            self.pointer["order_id"]="c"*64
            return self.qr
        self.read_qr.side_effect=changed
        with self.assertRaises(ReconciliationError):
            self.lookup()
        self.read_qr.assert_called_once()

    def status(self):
        from asaas_sandbox_pix_qr import get_mac_sandbox_payment_status
        return get_mac_sandbox_payment_status(self.db,order_id=self.order_id,
            installation_id=self.device_id,device_key="test")

    def test_status_pending_is_read_only(self):
        result=self.status()
        self.assertEqual(result,{"environment":"sandbox","order_id":self.order_id,
            "amount_cents":500,"status":"pending_sandbox","access_granted":False,
            "wallet_credited":False})
        self.read_qr.assert_not_called()
        self.db.transaction.return_value.create.assert_not_called()
        self.db.transaction.return_value.update.assert_not_called()

    def test_status_received_does_not_grant_access(self):
        self.payment.update(status="RECEIVED",netValue=Decimal("4.00"))
        self.assertEqual(self.status()["status"],"received_sandbox")
        self.assertFalse(self.status()["access_granted"])
        self.assertFalse(self.status()["wallet_credited"])
        self.db.transaction.return_value.create.assert_not_called()

    def test_status_rejects_invalid_provider_evidence(self):
        original=dict(self.payment)
        for change in ({"status":"REFUNDED"},{"status":"RECEIVED","netValue":Decimal("5.01")},
                       {"customer":"cus_other"},{"value":Decimal("4.99")},{"deleted":True}):
            with self.subTest(change=change),self.assertRaises(ReconciliationError):
                self.payment={**original,**change}
                self.status()
        self.read_qr.assert_not_called()

    def test_status_rejects_changed_order_after_lookup(self):
        def changed(*args):
            self.pointer["order_id"]="c"*64
            return self.payment
        self.read_payment.side_effect=changed
        with self.assertRaises(ReconciliationError):
            self.status()
        self.db.transaction.return_value.update.assert_not_called()
