"""Offline Android panel alerts. Use real Firestore transactions, fake Pix, supplier and push."""
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from flask import Flask
import firestore_auth as auth
import firestore_devices as devices
import notification_devices
import notification_fcm
import player_notices as notices
import stream_auto
import test_stream_auto as flows


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "emulator only")
class PlayerNotices(unittest.TestCase):
    def setUp(self):
        self.flow = flows.Automatic()
        self.addCleanup(self.flow.doCleanups)
        self.flow.setUp()
        self.db, self.owner = self.flow.db, self.flow.owner
        self.push = self.flow.push
        self.push.return_value = dict(sent=1, enabled=True, diagnostics={})
        self.inbox = notices.items(self.db, self.owner)

    def check_only_once(self, kind):
        docs = list(self.inbox.stream())
        self.assertEqual(len(docs),1)
        doc = docs[0]
        data = doc.to_dict()
        self.assertEqual(data["notice_kind"], kind)
        self.assertEqual(data["player_delivery"], "pending")
        for private in ("secret","example.test",self.flow.device["mac"],self.flow.device["id"]):
            self.assertNotIn(private,str(data))
        if kind == "player_registered":
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(lambda _: notices.dispatch(self.db,self.owner,doc.reference),range(2)))
        else:
            notices.drain(self.db)
        notices.drain(self.db)
        self.push.assert_called_once_with(self.db,self.owner,notices.TYPES[kind],notice_kind=kind,details=data["details"])
        self.assertIn("MAC …",data["body"])
        self.assertIn("Vencimento",data["body"])
        self.assertEqual(doc.reference.get().to_dict()["player_delivery"],"accepted")

    def test_first_catalog_device_only(self):
        for key in ("a","a","c"):
            devices.register(self.db,"premium",key*64,registration_hint="b"*64,catalog_trial=True)
        self.check_only_once("player_registered")

    def test_database_conflict_before_delivery_is_retried_once(self):
        from google.api_core.exceptions import Aborted
        self.flow.call()
        ref = next(self.inbox.stream()).reference
        original = self.db.transaction
        attempts = []
        def collision():
            attempts.append(1)
            if len(attempts) == 1:
                raise Aborted("emulator conflict")
            return original()
        with patch.object(self.db, "transaction", side_effect=collision):
            notices.dispatch(self.db,self.owner,ref)
        self.assertEqual(len(attempts),2)
        self.assertEqual(ref.get().to_dict()["player_delivery"],"accepted")
        notices.dispatch(self.db,self.owner,ref)
        self.push.assert_called_once()

    def test_trial_ready_only_once(self):
        self.assertEqual(self.flow.call().json["status"],"ready")
        for _ in range(2):
            self.assertEqual(self.flow.call(action="status").json["status"],"ready")
        self.check_only_once("stream_trial_ready")

    def test_paid_after_confirmation_only(self):
        _, _, job = self.flow.pix()
        self.assertEqual(list(self.inbox.stream()),[])
        self.flow.status = "paid"
        job.update({"due":0})
        stream_auto._process_due(self.db,self.flow.app)
        stream_auto._process_due(self.db,self.flow.app)
        docs = list(self.inbox.stream())
        self.assertEqual([d.get("notice_kind") for d in docs],["stream_paid","stream_month_ready"])
        self.assertIn("R$ 25,00",docs[0].get("body"))
        self.assertIn("em preparação",docs[0].get("body"))
        self.assertNotIn("expires_at",docs[0].get("details"))
        self.assertIn("expires_at",docs[1].get("details"))
        self.assertIn("disponível",docs[1].get("body"))
        notices.drain(self.db)
        notices.drain(self.db)
        self.assertEqual([c.kwargs["notice_kind"] for c in self.push.call_args_list],
                         ["stream_paid","stream_month_ready"])

    def test_paid_before_link_concurrent_dispatch(self):
        self.flow.paid_missing_link()
        for _ in range(2):
            self.assertEqual(self.flow.call(action="status").json["status"],"paid")
        doc, = self.inbox.stream()
        self.assertEqual(doc.get("notice_kind"),"stream_paid")
        self.assertNotIn(self.flow.device["mac"],str(doc.to_dict()))
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda _: notices.dispatch(self.db,self.owner,doc.reference),range(2)))
        notices.drain(self.db)
        self.push.assert_called_once()
        self.assertEqual(self.push.call_args.kwargs["notice_kind"],"stream_paid")

    def test_wrong_seller_never_notifies_payment(self):
        _,_,job = self.flow.pix()
        self.flow.collector = "456"
        self.flow.status = "paid"
        job.update({"due":0})
        self.assertEqual(self.flow.call(action="status").json["status"],"review")
        self.check_only_once("stream_review")
        self.assertIn("não confirmado",next(self.inbox.stream()).get("body"))

    def test_uncertain_order_only_goes_to_review(self):
        self.flow.supplier.side_effect = TimeoutError()
        for _ in range(2):
            self.assertEqual(self.flow.call().json["status"],"review")
        self.check_only_once("stream_review")

    def test_no_replay_and_no_untrusted_kind(self):
        for key, override in (("expired",dict(created_at=1)),("opened",dict(read=True)),
                              ("unknown",dict(notice_kind="test")),("wrong",dict(category="sales"))):
            row = dict(notice_kind="player_registered",category="customers",
                       created_at=int(time.time()),player_delivery="pending")
            self.inbox.document(key).set({**row, **override})
        notices.drain(self.db)
        self.push.assert_not_called()
        for key in ("expired","opened"):
            self.assertEqual(self.inbox.document(key).get().to_dict()["player_delivery"],"skipped")

    def test_uncertain_push_not_repeated(self):
        self.flow.call()
        self.push.side_effect=TimeoutError()
        notices.drain(self.db)
        notices.drain(self.db)
        self.push.assert_called_once()
        self.assertEqual(next(self.inbox.stream()).to_dict()["player_delivery"],"uncertain")

    def test_phone_enrollment_follows_login_and_logout(self):
        app = Flask(__name__)
        notification_devices.register_device_routes(app,self.db)
        self.db.collection("notification_preferences").document(self.owner).set(
            dict(enabled=True,categories={"customers":True, "sales":False}))
        token = auth.login(self.db,"chef","only-for-emulator",remember=True)["token"]
        phone = "emulator-device-123456789"
        res = app.test_client().put("/api/notifications/device",json={"token":phone},
                                    headers={"Authorization":"Bearer "+token})
        self.assertEqual(res.status_code,200)
        device = auth.ref(self.db,"private_notification_devices",auth.digest(phone)).get().to_dict()
        session = auth.ref(self.db,"sessions",auth.digest(token)).get().to_dict()
        self.assertEqual(device["expires_at"],session["expires_at"])
        self.assertGreater(device["expires_at"],time.time()+86400)
        def eligible(category):
            return notification_fcm.readiness(self.db,self.owner,category)["eligible"]
        self.assertEqual(eligible("customers"),1)
        self.assertEqual(eligible("sales"),0)
        auth.logout(self.db,token)
        self.assertEqual(eligible("customers"),0)
        self.push.assert_not_called()

    def test_startup_readiness_independent_from_diagnostic(self):
        with patch.object(notices,"inspect_receipt",side_effect=RuntimeError()), \
             self.assertLogs("player_notices", level="WARNING") as logs:
            notices.diagnostics(self.db)
        self.assertEqual(sum("player_devices" in line for line in logs.output),2)
        self.assertNotIn(self.owner,str(logs.output))
        self.push.assert_not_called()
