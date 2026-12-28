"""Offline transaction guards and mounted checkout contract."""
import ast
import os
from pathlib import Path
import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).parent
NOW = 1800000000
MAC = "02:AA:BB:CC:DD:EE"


class Denied(Exception):
    pass


def functions(filename, names, **scope):
    path = ROOT / (filename + ".py")
    nodes = [n for n in ast.walk(ast.parse(path.read_text()))
             if isinstance(n, ast.FunctionDef) and n.name in names]
    for n in nodes:
        n.decorator_list = []
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), scope)
    return SimpleNamespace(**scope)


class Centralization(unittest.TestCase):
    def setUp(self):
        self.row = dict(app="pro", mac=MAC, blocked=False, expires_at=None,
                        license_kind="founder_permanent", founder_authorized_at=NOW-1,
                        founder_authorization_source="admin_verified_v1")
        self.client = SimpleNamespace(transaction=lambda: object())
        rows = {"a"*32: dict(owner_id="seller", app="pro", expires_at=NOW+60),
                "b"*32: self.row}
        def ref(client, collection, key):
            value = {"device_macs": {"id":"b"*32}, "installations": rows.get(key),
                     "device_claim_codes": {"expires_at": NOW+60, "code_hash":"x"*24}}[collection]
            return SimpleNamespace(get=lambda **kw: SimpleNamespace(to_dict=lambda: value))
        self.api = functions("firestore_devices",
            {"state","trial","scoped_pilot_trial_status","transfer_license",
             "recover_installation","_activation_quote_in_transaction"},
            firestore=SimpleNamespace(transactional=lambda f:f), re=re, ref=ref,
            session_actor=lambda *args: ("seller", {"role":"master_revenda"}),
            digest=lambda x:x, DeviceError=Denied, time=SimpleNamespace(time=lambda:NOW),
            authenticated_device=lambda *args:(None,self.row))

    def test_expiry_field_required(self):
        del self.row["expires_at"]
        self.assertFalse(self.api.state(self.row,NOW)["active"])

    def test_archived(self):
        self.row["archived_at"] = NOW
        self.assertFalse(self.api.state(self.row,NOW)["active"])

    def test_invalid_founder_cannot_fall_back_to_trial(self):
        self.row.update(trial_started_at=NOW-1,expires_at=NOW-1+259200)
        self.assertFalse(self.api.state(self.row,NOW)["active"])

    def test_scoped_trial_preserves_permanent(self):
        result = self.api.scoped_pilot_trial_status(self.client,"id","key",MAC)
        self.assertTrue(result["active"])
        self.assertIsNone(result["expires_at"])

    def test_trial_rejected(self):
        with self.assertRaisesRegex(Denied,"Trial unavailable"):
            self.api.trial(self.client,"id","key")

    def test_checkout_rejected(self):
        with self.assertRaisesRegex(Denied,"^founder_license_not_for_sale$"):
            self.api._activation_quote_in_transaction(self.client,None,self.row,NOW)

    def test_transfer_destination(self):
        with self.assertRaisesRegex(Denied,"Target unavailable"):
            self.api.transfer_license(self.client,"token","a"*32,MAC,"x"*24)

    def test_recovery_destination(self):
        with self.assertRaisesRegex(Denied,"Target unavailable|Invalid target"):
            self.api.recover_installation(self.client,"token","a"*32,MAC,"x"*24)

    def test_same_host_preview(self):
        portal = functions("firestore_device_surface", {"portal"}, os=os, private=True, customer_service=lambda:False,
            jsonify=lambda **kw:kw, customer_trial_preview=False, automatic_trial=False,
            app_check_verifier=object(), enrollment_hash=None, registration_only=True,
            recovery_installation_id=None, app=SimpleNamespace(view_functions={})).portal
        with patch.dict(os.environ, {"IVEPLAY_PRIVATE_PORTAL_PREVIEW_ENABLED":"yes",
                "IVEPLAY_PANEL_MAC_PORTAL_ENABLED":"yes","IVEPLAY_PANEL_DEVICE_API_ENABLED":"yes",
                "IVEPLAY_PRIVATE_PAID_VISUAL_PORTAL_ENABLED":"yes"},clear=True):
            self.assertEqual(portal()["portal_url"],
                "https://iveplay-painel-homologacao.onrender.com/activation-preview")
