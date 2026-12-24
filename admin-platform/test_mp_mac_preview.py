"""Offline HTTP tests with isolated imports, no Firebase or payment credentials."""
import os
import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from pathlib import Path
import mac_license_transition_preflight as rules
import runpy


Invalid = rules.MacTransitionError


class PreviewTests(unittest.TestCase):
    def setUp(self):
        def scoped(p):
            p.start()
            self.addCleanup(p.stop)

        scoped(patch.dict(os.environ, {
            "IVEPLAY_COMMERCIAL_MAC_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_CHECKOUT_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_BROWSER_HTTP_ENABLED":"yes",
            "IVEPLAY_COMMERCIAL_ASAAS_ENVIRONMENT":"production",
            "FIRESTORE_EMULATOR_HOST":"",
            "IVEPLAY_MP_MAC_PREVIEW":"yes",
        }))
        scoped(patch.dict("sys.modules", {
            "firestore_devices":SimpleNamespace(DeviceError=Invalid),
            "asaas_payment_reconciliation":SimpleNamespace(ReconciliationError=RuntimeError),
            "mac_commercial_checkout":SimpleNamespace(CommercialPixCheckout=None),
        }))
        http=runpy.run_path(str(Path(__file__).with_name("commercial_checkout_http.py")))
        self.repo=Mock(spec=["_run","_device","_seller","redeem_ticket"])
        self.repo._run.side_effect=lambda fn: fn("tx")
        self.repo._device.return_value={"app":"original"}
        self.repo.redeem_ticket.return_value={"installation_id":"a"*32}
        self.client=http["create_commercial_checkout_app"](
            self.repo,ready=lambda:False,checkout=object(),clock=lambda:1800000000).test_client()
        self.path="/api/commercial/mac/mp-preview"
        self.headers={"Authorization":"Bearer "+"b"*43}
        self.data={"installation_id":"a"*32,"plan_months":3}

    def post(self, **extra):
        return self.client.post(self.path,json={**self.data,**extra},headers=self.headers)

    def test_catalog(self):
        for app in ("original","pro","premium","ultra_hd"):
            self.repo._device.return_value={"app":app}
            for months,cents in [(3,500),(6,1000),(12,2000)]:
                with self.subTest(app=app, months=months):
                    response=self.post(plan_months=months)
                    self.assertEqual(response.status_code,200)
                    result=response.get_json()
                    self.assertEqual(result["amount_cents"],cents)
                    self.assertIn(app.upper().replace("_"," "),result["title"])
                    self.assertIs(result["charge_created"],False)
                    self.assertIs(result["access_granted"],False)
                    self.assertNotIn("installation_id",result)
                    self.repo._device.assert_called_with("tx","a"*32,"b"*43)
                    self.repo._seller.assert_called_with("tx",{"app":app},1800000000)

    def test_pix_estimates_are_not_charges(self):
        import mp_mac_preview
        result = self.post().get_json()
        for months, net, fee in [(3, 500, 5), (6, 1000, 10), (12, 2000, 20)]:
            price = result["pix_estimates"][str(months)]
            self.assertEqual(price, dict(total_cents=net+fee, fee_cents=fee))
            self.assertEqual(rules.PIX_PLANS[months][1], net+79)
            self.assertEqual(mp_mac_preview.build_draft("original", months)["total_amount"],
                             f"{net//100}.00")
        self.assertFalse(result["charge_created"])

    def test_disabled(self):
        os.environ.pop("IVEPLAY_MP_MAC_PREVIEW")
        self.assertEqual(self.post().status_code,404)
        self.repo._run.assert_not_called()
        response=self.client.post("/api/commercial/mac/redeem",json={"ticket":"t"*43})
        self.assertEqual(response.get_json(),self.repo.redeem_ticket.return_value)

    def test_inputs(self):
        for bad in [True,3.0,"3",1,24,None]:
            self.assertEqual(self.post(plan_months=bad).status_code,409)
        for field in ["seller_id","app","amount_cents","access_granted"]:
            self.assertEqual(self.post(**{field:1}).status_code,409)
        self.assertEqual(self.client.post(self.path,json=self.data).status_code,409)
        self.assertEqual(self.post(installation_id="wrong").status_code,409)
        self.repo._run.assert_not_called()

    def test_denied(self):
        self.repo._device.return_value={"app":"other"}
        self.assertEqual(self.post().status_code,409)
        self.repo._device.return_value={"app":"pro"}
        self.repo._seller.side_effect=Invalid
        self.assertEqual(self.post().status_code,409)
        self.repo._device.side_effect=Invalid
        self.assertEqual(self.post().status_code,409)

    def test_opt_in(self):
        response=self.client.post("/api/commercial/mac/redeem",json={"ticket":"t"*43})
        self.assertIs(response.get_json()["mp_preview"],True)
        self.assertEqual(self.post().headers["Cache-Control"],"no-store")
