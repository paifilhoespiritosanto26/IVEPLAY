"""Offline route tests. No credentials, Firestore, payment or delivery calls."""
import ast
import os
from pathlib import Path
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch
import founder_sale_inbox as sales

import hashlib

PID = "pay_offline_test"
OID = "b" * 64
FID = hashlib.sha256(("mac-production:" + PID).encode()).hexdigest()
TERMS = dict(seller_id="merchant", installation_id="c"*32, environment="production",
             order_id=OID, payment_id=PID, amount_cents=500, plan_months=3,
             duration_days=90, external_reference="iveplay-mac-"+OID)
ORDER = dict(TERMS, status="fulfilled", app="pro", currency="BRL",
             billing_type="PIX", fulfillment_id=FID)
EVENT = dict(TERMS, actor_id="merchant", action="activation")
RECEIPT = dict(TERMS, verified=True, verified_payment_id=PID,
               access_granted=True, wallet_credited=True)
ROOT = dict(status="active", role="super_admin", parent_id=None)
NOTICE = dict(created_at=200, category="sales", notice_kind="sales",
              environment="production", fulfillment_id=FID, body="sensitive")
SALE = dict(TERMS, event_id=FID, sale_cents=500)


class DB:
    def __init__(self, data, path=""):
        self.data, self.path = data, path
        self.id = path.split("/")[-1]
        self.exists = path in data

    def collection(self, key):
        return DB(self.data, self.path + "/" + key)

    document = collection

    def get(self, **kw):
        return self

    def to_dict(self):
        return self.data.get(self.path)

    def order_by(self, *args, **kw):
        return self

    def limit(self, n):
        return self

    def stream(self, **kw):
        return [DB(self.data, path) for path in self.data if path.rpartition("/")[0] == self.path]

    def get_all(self, refs, **kw):
        return refs + refs

    def transaction(self):
        return self

    def set(self, ref, data):
        self.data[ref.path] = data

    def update(self, ref, data):
        self.data[ref.path].update(data)


class TestFounderInbox(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, IVEPLAY_FOUNDER_SALE_INBOX="yes",
                         IVEPLAY_INBOX_PANEL_FOUNDER_ID="panel",
                         IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID="merchant")
        env.start()
        self.addCleanup(env.stop)
        self.actor = ("panel", ROOT.copy())
        self.notice = "/notification_inboxes/merchant/items/" + FID
        self.remote = DB({self.notice: NOTICE.copy(), "/accounts/merchant": dict(ROOT, id="merchant", source="commercial_bootstrap_v1"),
                          "/system/super_admin": dict(account_id="merchant"),
                          "/credit_events/"+FID: EVENT.copy(),
                          "/commercial_mac_orders/"+OID: ORDER.copy(),
                          "/commercial_mac_receipts/"+PID: RECEIPT.copy(),
                          "/activation_sales/" + FID: SALE.copy()})
        self.local = DB({"/system/super_admin": dict(account_id="panel"), "/notification_inboxes/panel/items/local": dict(created_at=1)})
        self.req = Obj(headers={"Authorization": "Bearer mock"},
                       get_json=lambda **kw: {"ids": self.ids})
        modules = patch.dict("sys.modules", {
            "google.cloud": Obj(firestore=Obj(transactional=lambda f: f,
                                              Query=Obj(DESCENDING="DESCENDING"))),
            "firestore_auth": Obj(session_actor=lambda *a: self.actor, AuthError=PermissionError)})
        modules.start()
        self.addCleanup(modules.stop)
        recent = patch.object(sales, "recent", side_effect=lambda s: sales.sale_items(self.remote, s))
        self.lookup = recent.start()
        self.addCleanup(recent.stop)
        # Exercise the actual nested endpoints independently of unrelated panel services.
        source = Path(__file__).with_name("firestore_panel_homologation.py")
        tree = ast.parse(source.read_text(encoding="utf8"))
        scope = dict(client=self.local, request=self.req, sales=sales,
                     jsonify=lambda **kw: Obj(headers={}, **kw))
        for fn in ast.walk(tree):
            if isinstance(fn, ast.FunctionDef) and fn.name in ("notification_inbox","notification_read"):
                fn.decorator_list = []
                exec(compile(ast.Module([fn], []), str(source), "exec"), scope)
        self.get, self.post = scope["notification_inbox"], scope["notification_read"]

    def test_prior_sale_once_and_mark_read(self):
        result = self.get()
        self.assertEqual(result.unread_recent, 2)
        self.assertEqual(len(result.items), 2)
        self.assertNotIn("sensitive", str(result.items))
        self.assertNotIn(FID, str(result.items))
        self.ids = [r["id"] for r in result.items]
        self.assertEqual(self.ids[1], "local")
        self.assertEqual(self.post().updated, 2)
        self.post()
        self.assertEqual(self.get().unread_recent, 0)
        self.assertEqual(self.remote.data[self.notice], NOTICE)
        self.assertEqual(len(self.local.data), 3)

    def test_unauthorized(self):
        for self.actor in [("other", ROOT), ("panel", dict(ROOT, role="master")),
                           ("panel", dict(ROOT, source="hosted_panel_sandbox_login"))]:
            self.get()
            self.ids = ["sale_" + FID]
            self.assertEqual(self.post()[1], 400)
        self.lookup.assert_not_called()

    def test_wrong_seller(self):
        self.remote.data["/activation_sales/" + FID]["seller_id"] = "other"
        self.assertEqual(self.get().unread_recent, 1)

    def test_sandbox(self):
        self.remote.data[self.notice]["environment"] = "sandbox"
        self.assertEqual(self.get().unread_recent, 1)

    def test_inactive(self):
        self.remote.data["/accounts/merchant"]["status"] = "blocked"
        self.assertEqual(self.get().unread_recent, 1)

    def test_disabled(self):
        del os.environ["IVEPLAY_FOUNDER_SALE_INBOX"]
        self.assertEqual(self.get().unread_recent, 1)
        self.lookup.assert_not_called()

    def test_unavailable(self):
        self.lookup.side_effect = TimeoutError
        with self.assertLogs(level="WARNING"):
            self.assertEqual(self.get().unread_recent, 1)
        self.ids = ["sale_" + FID]
        self.assertEqual(self.post()[1], 503)

    def test_forged(self):
        self.ids = ["local", "sale_" + FID]
        self.assertEqual(self.post()[1], 400)
        self.assertEqual(self.get().unread_recent, 2)

    def test_limit(self):
        for i in range(55):
            self.local.data["/notification_inboxes/panel/items/" + str(i)] = dict(created_at=i)
        self.assertEqual(self.get().unread_recent, 50)

    def test_missing_binding(self):
        del os.environ["IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID"]
        self.get()
        self.lookup.assert_not_called()

    def test_no_sale(self):
        del self.remote.data["/activation_sales/" + FID]
        self.assertEqual(self.get().unread_recent, 1)

    def test_read_status_preserved(self):
        self.remote.data[self.notice]["read"] = True
        self.assertEqual(self.get().unread_recent, 1)
        self.assertTrue(self.get().items[0]["read"])

    def test_private_only_read_does_not_need_remote(self):
        self.ids = ["local"]
        self.assertEqual(self.post().updated, 1)
        self.lookup.assert_not_called()

    def test_both_founder_locks_required(self):
        for db in (self.local, self.remote):
            with patch.dict(db.data, {"/system/super_admin": {"account_id":"other"}}):
                self.assertEqual(self.get().unread_recent, 1)

    def test_app_labels_and_no_identifiers(self):
        for code, label in sales.APPS.items():
            self.remote.data["/commercial_mac_orders/"+OID]["app"] = code
            rows = self.get().items
            self.assertIn("IVEPLAY " + label + " concluída", rows[0]["body"])
            for secret in (PID, OID, FID, TERMS["installation_id"]):
                self.assertNotIn(secret, str(rows))

    def test_pending_pro_is_not_a_sale(self):
        for status in ("draft", "prepared", "charge_reserved", "payment_bound", "payment_verified", "trial"):
            self.remote.data["/commercial_mac_orders/"+OID]["status"] = status
            self.assertEqual(self.get().unread_recent, 1)

    def test_pro_without_receipt(self):
        del self.remote.data["/commercial_mac_receipts/"+PID]
        self.assertEqual(self.get().unread_recent, 1)

    def test_pro_rejected_evidence(self):
        cases = {
            "/commercial_mac_receipts/"+PID: dict(environment="sandbox", verified=False,
                verified_payment_id="pay_other", access_granted=False, wallet_credited=False,
                amount_cents=1000, installation_id="d"*32),
            "/credit_events/"+FID: dict(actor_id="other", action="test", seller_id="other"),
            "/commercial_mac_orders/"+OID: dict(app="other", billing_type="TEST", fulfillment_id="f"*64)
        }
        for path, values in cases.items():
            for field, value in values.items():
                with self.subTest(field=field), patch.dict(self.remote.data[path], {field: value}):
                    self.assertEqual(self.get().unread_recent, 1)

    def test_pro_offline_checkout_to_inbox(self):
        from mac_commercial_order_draft import draft_commercial_order
        from mac_license_transition_preflight import validate_mac_provider_payment, MacTransitionError
        from mac_production_ledger_plan import plan_production_mac_ledger
        now = 1800000000
        for months, gross, days in [(3, 5, 90), (6, 10, 180), (12, 20, 365)]:
            device = dict(owner_id="merchant", app="pro", blocked=False,
                          mac="02:00:00:00:00:01", key_hash="1"*64, license_kind="unknown")
            args = dict(order_id=OID, installation_id=TERMS["installation_id"],
                        device=device, seller_id="merchant", customer_id="cus_offline",
                        plan_months=months, now=now)
            draft = draft_commercial_order(**args)
            self.assertEqual(draft["amount_cents"], gross*100)
            with self.assertRaises(MacTransitionError):
                draft_commercial_order(**args, pending_order={"order_id": OID})
            order = dict(draft, status="payment_bound", payment_id=PID)
            provider = dict(id=PID, deleted=False, status="RECEIVED", billingType="PIX",
                            customer="cus_offline", externalReference=draft["external_reference"],
                            value=gross, netValue=gross-1)
            with self.assertRaises(MacTransitionError):
                validate_mac_provider_payment(dict(provider, status="PENDING"), order)
            validated, receipt = validate_mac_provider_payment(provider, order)
            wallet = dict(seller_id="merchant", environment="production", currency="BRL",
                          available_cents=100, reserved_cents=0, revision=0)
            inputs = (validated, dict(order,status="payment_verified"), receipt, device, ROOT,
                      dict(account_id="merchant", balance=0), dict(order_id=OID), wallet)
            plan = plan_production_mac_ledger(*inputs, None, now)
            self.assertEqual(plan["device_update"]["expires_at"], now + days*86400)
            self.assertEqual(plan["seller_wallet_update"]["available_cents"], 100+(gross-1)*100)
            self.assertEqual(plan["device_update"]["license_kind"], "paid")
            self.assertEqual(device["license_kind"], "unknown")
            with self.assertRaises(MacTransitionError):
                plan_production_mac_ledger(*inputs, plan["deposit"], now)
            self.remote.data.update({
                "/commercial_mac_orders/"+OID: dict(order,status="fulfilled",fulfillment_id=FID),
                "/credit_events/"+FID: dict(plan["credit_event"], **validated, order_id=OID),
                "/activation_sales/"+FID: plan["sale"],
                "/commercial_mac_receipts/"+PID: dict(receipt,access_granted=True,wallet_credited=True)})
            self.assertEqual([i["category"] for i in self.get().items].count("sales"), 1)
            self.assertIn("IVEPLAY PRO", self.get().items[0]["body"])
