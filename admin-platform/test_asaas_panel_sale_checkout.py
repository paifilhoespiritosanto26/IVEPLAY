"""Targeted tests of the panel-sale Asaas bridge; no external HTTP or real funds."""
import json
import os
import unittest
import uuid
from decimal import Decimal
from unittest.mock import patch, MagicMock

from google.cloud import firestore
from firestore_auth import bootstrap, login, create_panel, username_key
from firestore_api_pilot import create_app
from asaas_panel_sale_checkout import (
    configuration, create_panel_sandbox_charge, read_panel_sandbox_payment,
)
from asaas_payment_reconciliation import ReconciliationError


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class PanelSandboxCheckoutTests(unittest.TestCase):
    def setUp(self):
        self.db = firestore.Client(project="demo-panel-pix-" + uuid.uuid4().hex[:8])
        self.addCleanup(self.db.close)
        self.env = {
            "ASAAS_ENVIRONMENT": "sandbox",
            "ASAAS_API_KEY": "$aact_hmlg_fixture",
            "IVEPLAY_ASAAS_RECONCILIATION": "yes",
            "IVEPLAY_ASAAS_PANEL_CHECKOUT_ENABLED": "yes",
            "IVEPLAY_ASAAS_TEST_CUSTOMER_ID": "cus_fixture",
        }
        p = patch.dict(os.environ, self.env)
        p.start()
        self.addCleanup(p.stop)
        pw = "test-password-123456"
        bootstrap(self.db, "founder", pw)
        root = login(self.db, "founder", pw)["token"]
        self.seller = create_panel(self.db, root, "seller", pw, "ultra_master", 365)["id"]
        token = login(self.db, "seller", pw)["token"]
        api = create_app(self.db).test_client()
        offer = api.post("/api/panel-sale/offers",
                         headers={"Authorization": "Bearer " + token},
                         json={"role": "master_revenda", "mode": "monthly",
                               "days": 30, "price_cents": 15000})
        self.assertEqual(offer.status_code, 201)
        self.proof = {"offer_id": offer.json["offer_id"], "request_id": uuid.uuid4().hex}
        order = api.post("/api/panel-sale/orders", json=self.proof)
        self.assertEqual(order.status_code, 201)
        self.order_id = order.json["order_id"]
        registration = api.post("/api/panel-sale/registrations", json={
            **self.proof, "full_name": "Test Buyer", "email": "buyer@example.invalid",
            "whatsapp": "27900000000", "username": "buyer", "password": pw,
            "confirm_password": pw,
        })
        self.assertEqual(registration.status_code, 201)
        self.assertEqual(api.post("/api/panel-sale/charges", json=self.proof).status_code, 201)
        self.payment = {
            "id": "pay_fixture", "status": "PENDING", "deleted": False,
            "billingType": "PIX", "customer": "cus_fixture",
            "externalReference": "iveplay-panel-" + self.order_id,
            "value": Decimal("150.00"),
        }

    def assert_no_access_or_wallet(self):
        self.assertFalse(self.db.collection("usernames").document(username_key("buyer")).get().exists)
        self.assertFalse(self.db.collection("sim_wallets").document(self.seller).get().exists)

    def test_verified_charge_qr_receipt_and_duplicate(self):
        with patch("asaas_panel_sale_checkout.urllib.request.build_opener") as opener, \
             patch("asaas_panel_sale_checkout.retrieve_payment", return_value=self.payment) as retrieve:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status = 201
            response.read.return_value = b'{"id":"pay_fixture"}'
            result = create_panel_sandbox_charge(self.db, **self.proof)
            self.assertEqual(result["amount_cents"], 15000)
            self.assertFalse(result["access_granted"])
            self.assertFalse(result["wallet_credited"])
            req = opener.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url, "https://api-sandbox.asaas.com/v3/payments")
            self.assertEqual(json.loads(req.data)["externalReference"], self.payment["externalReference"])
            with self.assertRaises(ReconciliationError):
                create_panel_sandbox_charge(self.db, **self.proof)
            self.assertEqual(opener.return_value.open.call_count, 1)
            with patch("asaas_sandbox_pix_qr._retrieve_qr", return_value={
                "payment_id": "pay_fixture", "payload": "fixture", "encodedImage": "fixture",
                "expirationDate": "fixture",
            }) as qr:
                pending = read_panel_sandbox_payment(self.db, **self.proof, qr=True)
                qr.assert_called_once_with(self.env["ASAAS_API_KEY"], "pay_fixture", 15000)
                self.assertEqual(pending["status"], "pending_sandbox")
                self.assertNotIn("payment_id", pending)
            retrieve.return_value = {**self.payment, "value": Decimal("149.99")}
            with self.assertRaises(ReconciliationError):
                read_panel_sandbox_payment(self.db, **self.proof)
            retrieve.return_value = {**self.payment, "status": "RECEIVED", "netValue": Decimal("149.00")}
            paid = read_panel_sandbox_payment(self.db, **self.proof)
            self.assertEqual((paid["gross_cents"], paid["net_cents"], paid["provider_fee_cents"]),
                             (15000, 14900, 100))
            self.assertFalse(paid["access_granted"])
            self.assertFalse(paid["wallet_credited"])
            with self.assertRaises(ReconciliationError):
                read_panel_sandbox_payment(self.db, **self.proof, qr=True)
        self.assert_no_access_or_wallet()

    def test_uncertain_post_never_repeated(self):
        with patch("asaas_panel_sale_checkout.urllib.request.build_opener") as opener:
            opener.return_value.open.side_effect = TimeoutError("fixture")
            for _ in range(2):
                with self.assertRaises(ReconciliationError):
                    create_panel_sandbox_charge(self.db, **self.proof)
            self.assertEqual(opener.return_value.open.call_count, 1)
        self.assert_no_access_or_wallet()

    def test_configuration_refuses_production_and_disabled_flag(self):
        for invalid in ({"ASAAS_ENVIRONMENT": "production"},
                        {"IVEPLAY_ASAAS_PANEL_CHECKOUT_ENABLED": "no"}):
            with patch.dict(os.environ, invalid):
                with self.assertRaises(ReconciliationError):
                    configuration(self.db)
        self.assert_no_access_or_wallet()
