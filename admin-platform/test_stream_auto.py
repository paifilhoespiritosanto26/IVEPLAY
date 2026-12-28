"""Offline processing with real Firestore transactions and simulated supplier/Pix endpoints."""
import os
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from unittest.mock import patch
import stream_auto as auto
import streaming_center as center
import test_stream_mobile as mobile
from test_sigma_fsplay import TRIAL, MONTH

PIX="000201010212BR.GOV.BCB.PIX0000000000000"
OID="ORD"+"A"*24
EMAIL="cliente@example.test"


class WorkerStartup(unittest.TestCase):
    def test_preload_has_no_threads_and_each_worker_starts_once(self):
        from flask import Flask
        app = Flask("stream-worker")
        app.add_url_rule("/health", view_func=lambda: "ready")
        db = object()
        with patch.dict(os.environ, SIGMA_API_TOKEN="offline", FIRESTORE_EMULATOR_HOST=""), \
             patch("stream_auto.os.getpid", return_value=101) as pid, \
             patch("stream_auto.start") as start, patch("sigma_panel.start_probe") as probe:
            self.assertTrue(auto.defer_start(db, app))
            self.assertFalse(auto.defer_start(db, app))
            start.assert_not_called()
            probe.assert_not_called()
            http = app.test_client()
            for count in (1, 2):
                pid.return_value = 101 + count
                self.assertEqual(http.get("/health").data, b"ready")
                self.assertEqual(http.get("/health").data, b"ready")
                self.assertEqual(start.call_count, count)
                start.assert_called_with(db, app)
                self.assertEqual(probe.call_count, count)

    def test_start_failure_retries_and_probe_failure_preserves_queue(self):
        from flask import Flask
        app = Flask("stream-boot-retry")
        app.add_url_rule("/health", view_func=lambda: "ready")
        with patch.dict(os.environ, SIGMA_API_TOKEN="offline", FIRESTORE_EMULATOR_HOST=""), \
             patch("stream_auto.start", side_effect=[RuntimeError(), None]) as start, \
             patch("sigma_panel.start_probe", side_effect=RuntimeError()) as probe:
            self.assertTrue(auto.defer_start(object(), app))
            http = app.test_client()
            for _ in range(3):
                self.assertEqual(http.get("/health").data, b"ready")
            self.assertEqual(start.call_count, 2)
            probe.assert_called_once()


@unittest.skipUnless(os.getenv("FIRESTORE_EMULATOR_HOST"), "emulator only")
class Automatic(unittest.TestCase):
    create=mobile.MobileTests.create
    call=mobile.MobileTests.call

    def setUp(self):
        mobile.MobileTests.setUp(self)
        self.enterContext(patch.dict(os.environ,IVEPLAY_MP_FOUNDER_CHECKOUT="yes",
            MP_PRODUCTION_SELLER_ID="123",MP_PRODUCTION_ACCESS_TOKEN="APP_USR-offline",
            MP_PRODUCTION_WEBHOOK_SECRET="offline-only-testing"))
        self.data.update(flow="auto1")
        self.trial=dict(TRIAL,is_adult=False)
        self.month=dict(MONTH,is_adult=False,duration=1,duration_in="months")
        self.catalog=self.enterContext(patch("sigma_panel.catalog",return_value=[self.trial,self.month]))
        self.enterContext(patch("sigma_panel._trial_plans",None))
        self.balance=self.enterContext(patch("sigma_panel.snapshot",return_value=dict(status="connected",credits=4)))
        self.supplier=self.enterContext(patch("sigma_issue.create_customer",side_effect=self.issue))
        self.api=self.enterContext(patch("mp_orders.api",side_effect=self.provider))
        self.creations=[]
        self.status="waiting"
        self.collector="123"

    def issue(self, package, trial):
        expiry=int(time.time())+(14400 if trial else 2592000)
        return dict(id="user",server_id="server",package_id=package["id"],status="ACTIVE",
                    connections=1,is_trial=package["is_trial"],expires_at=datetime.fromtimestamp(
                        expiry, timezone.utc).isoformat(),m3u_url="https://example.test/get.php?username=user&password=secret")

    def provider(self,path,payload=None,key=None):
        if path=="/users/me":
            return dict(id=123,site_id="MLB",tags=[],status=dict(site_status="active"))
        if path=="/v1/orders":
            self.assertEqual(payload["total_amount"],"25.00")
            self.assertEqual(payload["payer"],dict(email=EMAIL))
            self.assertEqual(payload["transactions"]["payments"][0]["payment_method"]["id"],"pix")
            self.reference=payload["external_reference"]
            self.creations.append(key)
        if path in ("/v1/orders","/v1/orders/"+OID):
            state,detail={"paid":("processed","accredited"),"waiting":("action_required","waiting_transfer"),
                          "closed":("expired","expired"),"refund":("refunded","refunded")}[self.status]
            amount="25.00" if self.status=="paid" else "0"
            pay=dict(id="PAY"+"B"*24,status=state,status_detail=detail,paid_amount=amount,
                     amount="25.00",reference={"id":"456"},
                     payment_method=dict(id="pix",type="bank_transfer",qr_code=PIX))
            return dict(id=OID,external_reference=self.reference,user_id="123",country_code="BRA",currency="BRL",
                        type="online",processing_mode="automatic",total_amount="25.00",status=state,
                        status_detail=detail,total_paid_amount=amount,transactions=dict(payments=[pay]))
        if path=="/v1/payments/456":
            return dict(id=456,payment_method_id="pix",live_mode=True,collector_id=self.collector,
                external_reference=self.reference,currency_id="BRL",status="approved",status_detail="accredited",
                transaction_amount="25.00",transaction_amount_refunded=0,transaction_details=dict(net_received_amount="24.60"))
        raise AssertionError(path)

    def order(self):
        box=mobile.mobile.mailbox(self.db,self.data["id"],self.data["kind"]).get().to_dict()
        key=box["order"]
        return key,center.orders(self.db,self.owner).document(key),self.db.collection(auto.QUEUE).document(key)

    def pix(self):
        self.data.update(kind="calendar")
        self.assertEqual(self.call(action="status").json["status"],"available")
        reply=self.call(email=EMAIL).json
        self.assertEqual(reply["status"],"pix",reply)
        self.assertEqual(reply["pix_code"],PIX)
        self.supplier.assert_not_called()
        return self.order()

    def test_automatic_trial_repeated_once(self):
        with ThreadPoolExecutor(3) as pool:
            replies=list(pool.map(lambda _:self.call().json,range(3)))
        self.assertTrue(all(x["status"] in ("preparing","ready") for x in replies))
        self.assertEqual(self.call(action="status").json["status"],"ready")
        self.supplier.assert_called_once()
        self.api.assert_not_called()

    def test_wait_then_paid_while_closed(self):
        key,order,job=self.pix()
        self.assertEqual(self.call(email=EMAIL).json["status"],"pix")
        self.assertEqual(len(self.creations),1)
        self.assertNotIn(EMAIL,str([order.get().to_dict(),job.get().to_dict()]))
        self.assertNotIn(PIX,str(order.get().to_dict()))
        job.update({"due":0})
        auto.advance(self.db,key)
        self.supplier.assert_not_called()
        self.status="paid"
        job.update({"due":0})
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(lambda _:auto.advance(self.db,key),range(3)))
        self.assertEqual(order.get().to_dict()["state"],"done")
        self.assertFalse(job.get().exists)
        self.assertTrue(self.db.collection("stream_pix_receipts").document("456").get().exists)
        self.assertEqual(self.call(action="status").json["status"],"ready")
        self.assertEqual(self.call(email=EMAIL).json["status"],"ready")
        self.supplier.assert_called_once()
        self.assertEqual(len(self.creations),1)

    def test_expired_order_never_issues(self):
        key,order,job=self.pix()
        self.status="closed"
        job.update({"due":0})
        auto.advance(self.db,key)
        self.assertEqual(order.get().to_dict()["state"],"cancelled")
        self.supplier.assert_not_called()

    def test_paid_background_job_rechecks_commercial_license_in_panel_context(self):
        from flask import current_app, has_app_context
        key, order, job = self.pix()
        self.status = "paid"
        self.doc.update({"expires_at": 1})
        job.update({"due": 0})
        worker = object()
        self.app.extensions["iveplay_commercial_scheduler"] = worker

        def commercial(owner, actor, ident, binding, now):
            self.assertIs(current_app.extensions["iveplay_commercial_scheduler"], worker)
            self.assertEqual(ident, self.data["id"])
            return dict(app="pro", mac=self.data["mac"], key_hash=binding)

        with patch("stream_mobile.commercial_device", side_effect=commercial) as verify, \
             ThreadPoolExecutor(1) as pool:
            pool.submit(auto._process_due, self.db, self.app).result()
            self.assertFalse(pool.submit(has_app_context).result())
        verify.assert_called_once()
        self.assertEqual(order.get().to_dict()["state"], "done")
        self.assertFalse(job.get().exists)
        self.supplier.assert_called_once()

    def test_wrong_merchant_never_issues(self):
        key,order,job=self.pix()
        self.collector="456"
        self.status="paid"
        job.update({"due":0})
        self.assertEqual(self.call(action="status").json["status"],"review")
        self.supplier.assert_not_called()

    def test_unconfirmed_cannot_be_forced(self):
        key,order,job=self.pix()
        self.assertEqual(self.call(email=EMAIL,paid="yes").status_code,400)
        response=self.app.test_client().post("/api/founder/sigma/issue",json=dict(
            id=key,package="month",server="server",confirmed=True,paid=True,cost=1),
            headers={"Authorization":"Bearer "+self.session})
        self.assertEqual(response.status_code,400)
        self.supplier.assert_not_called()
        self.status="refund"
        job.update({"due":0})
        self.assertEqual(self.call(action="status").json["status"],"review")
        self.supplier.assert_not_called()

    def test_ambiguous_post_is_held(self):
        self.supplier.side_effect=TimeoutError()
        self.assertEqual(self.call().json["status"],"review")
        self.assertEqual(self.call().json["status"],"review")
        self.supplier.assert_called_once()

    def refused_trial(self):
        import sigma_fsplay
        self.supplier.side_effect = sigma_fsplay.SigmaError("request refused", 400)
        self.assertEqual(self.call().json["status"], "review")
        key, order, job = self.order()
        self.assertFalse(job.get().exists)
        scope = mobile.devices.digest(self.data["app"] + ":" + self.data["mac"])
        self.enterContext(patch.dict(os.environ, IVEPLAY_RETRY_TRIAL=str(int(time.time())+900)+":"+scope))
        self.catalog.return_value.append(dict(self.trial, id="other"))
        return key, order, job

    def test_retry_trial_requires_one_confirmed_request_on_original_mailbox(self):
        key, order, job = self.refused_trial()
        original = order.get().to_dict()
        self.supplier.side_effect = self.issue
        for _ in range(2):
            self.assertEqual(self.call(action="status").json["status"], "available")
        self.assertEqual(order.get().to_dict(), original)
        self.assertFalse(job.get().exists)
        self.assertEqual(self.call(public="changed").status_code, 400)
        self.supplier.assert_called_once()
        with ThreadPoolExecutor(2) as pool:
            replies = list(pool.map(lambda _: self.call().json, range(2)))
        self.assertTrue(all(r["status"] in ("ready", "preparing") for r in replies))
        ready = self.call(action="status").json
        self.assertEqual((ready["status"],ready["order"]), ("ready",key))
        self.assertEqual(self.call().json, ready)
        self.assertEqual(self.supplier.call_count, 2)
        self.assertFalse(job.get().exists)
        final = order.get().to_dict()
        self.assertEqual(final["previous_trial_package"], original["sigma_package"])
        self.assertEqual(final["sigma_package"], "other")
        self.assertEqual(final["previous_trial_http"], 400)
        self.assertEqual(final["created_at"], original["created_at"])
        self.api.assert_not_called()

    def test_retry_no_equivalent_package_never_reuses_refused_one(self):
        key, order, job = self.refused_trial()
        self.catalog.return_value[-1]["credits"] = 1
        self.assertEqual(self.call().json["status"], "review")
        self.assertFalse(job.get().exists)
        self.supplier.assert_called_once()
        self.api.assert_not_called()

    def test_four_hour_package_preferred_when_advertised(self):
        self.trial["duration"] = 3
        self.catalog.return_value.append(dict(self.trial, id="zz", duration=4, duration_in="HOURS"))
        self.assertEqual(auto.select(True)[0]["id"], "zz")

    def test_dynamic_trial_only_with_current_confirmed_duration(self):
        import sigma_fsplay
        self.trial["duration"] = 3
        with patch.dict(os.environ, IVEPLAY_CHANNEL_TRIAL_HOURS="3"):
            self.assertNotIn("trial_hours", sigma_fsplay.preview(self.trial, trial=True).body)
            self.assertEqual(self.call(action="status").json["status"], "unavailable")
            quote = self.call(action="status", trial_hours="0").json
            self.assertEqual((quote["status"],quote["trial_hours"]), ("available",3))
            for duration in (0, "2", "0", "03", "-3", 3):
                self.assertEqual(self.call(trial_hours=duration).status_code,400)
            self.assertEqual(self.call(trial_hours="4").json["status"], "unavailable")
            self.assertEqual(self.call().json["status"], "unavailable")
            self.supplier.assert_not_called()
            self.api.assert_not_called()
            def issue(package, trial):
                return dict(self.issue(package, trial), expires_at=datetime.fromtimestamp(
                    time.time()+10800,timezone.utc).isoformat())
            self.supplier.side_effect=issue
            reply = self.call(trial_hours="3").json
            self.assertEqual(reply["status"],"ready")
            self.assertLess(abs(reply["expires"]-time.time()-10800),15)
            self.assertEqual(self.call(action="status").json["order"],reply["order"])
            self.supplier.assert_called_once()
        self.assertEqual(self.call(action="status",trial_hours="0").json["order"],reply["order"])
        self.api.assert_not_called()

    def test_4h_denial_can_be_reconfirmed_at_native_3h(self):
        key, order, job = self.refused_trial()
        self.trial["duration"] = 3
        self.catalog.return_value[-1]["duration"] = 3
        with patch.dict(os.environ, IVEPLAY_RETRY_TRIAL_HOURS="3"):
            self.assertEqual(auto.trial_hours(),4)
            self.assertEqual(self.call(action="status").json["status"],"unavailable")
            self.assertEqual(self.call(action="status", trial_hours="0").json["trial_hours"],3)
            self.assertEqual(self.call(trial_hours="4").json["status"],"unavailable")
            self.supplier.assert_called_once()
            self.supplier.side_effect=None
            self.supplier.return_value=dict(self.issue(self.catalog.return_value[-1],True),
                expires_at=datetime.fromtimestamp(time.time()+10800,timezone.utc).isoformat())
            self.assertEqual(self.call(trial_hours="3").json["status"],"ready")
            self.assertEqual(order.get().to_dict()["trial_hours"],3)
            self.assertEqual(self.supplier.call_count,2)
            self.assertFalse(job.get().exists)
        self.api.assert_not_called()

    def test_no_confirmation_for_known_missing_duration(self):
        with patch("sigma_panel._trial_plans", (time.monotonic()+60, {3})):
            self.assertEqual(self.call(action="status",trial_hours="0").json["status"],"unavailable")
            self.assertEqual(self.call(trial_hours="4").json["status"],"unavailable")
            self.supplier.assert_not_called()

    def test_package_validation_switches_once_without_manual_approval(self):
        import sigma_fsplay
        rejected = sigma_fsplay.SigmaError("request refused", 400, field="package_id")
        self.catalog.return_value.append(dict(self.trial, id="second"))
        self.supplier.side_effect = [rejected, self.issue(self.catalog.return_value[-1], True)]
        self.assertEqual(self.call().json["status"], "preparing")
        key, order, job = self.order()
        self.assertTrue(job.get().exists)
        auto._process_due(self.db, self.app)
        self.assertEqual(self.call(action="status").json["status"], "ready")
        self.assertEqual([c.args[0]["id"] for c in self.supplier.call_args_list], ["demo","second"])
        self.assertFalse(job.get().exists)
        self.assertEqual(order.get().to_dict()["previous_trial_package"], "demo")
        self.api.assert_not_called()

    def test_package_denial_twice_stops_without_third_try(self):
        import sigma_fsplay
        self.catalog.return_value.extend(dict(self.trial, id=k) for k in ("second","third"))
        self.supplier.side_effect = sigma_fsplay.SigmaError("request refused", 400, field="package_id")
        self.assertEqual(self.call().json["status"], "preparing")
        for _ in range(3):
            self.assertEqual(self.call(action="status").json["status"], "review")
        self.assertEqual(self.supplier.call_count, 2)
        self.api.assert_not_called()

    def reconcile_refused(self, action):
        from google.cloud import firestore
        key, order, job = self.refused_trial()
        @firestore.transactional
        def manage(tx):
            return center.manage(self.db, tx, self.owner, dict(action=action, id=key,
                delivered=action=="done", expiry=int(time.time())+10800, reconciled=True), int(time.time()))
        manage(self.db.transaction())
        return key, order, job

    def test_reconciled_cancellation_replaced_only_on_same_device_confirmation(self):
        old_key, old, old_job = self.reconcile_refused("cancelled")
        original = old.get().to_dict()
        self.trial["duration"] = self.catalog.return_value[-1]["duration"] = 3
        self.supplier.side_effect=None
        self.supplier.return_value=dict(self.issue(self.catalog.return_value[-1],True),
            expires_at=datetime.fromtimestamp(time.time()+10800,timezone.utc).isoformat())
        with patch.dict(os.environ, IVEPLAY_CHANNEL_TRIAL_HOURS="3"):
            self.assertEqual(self.call(action="status", trial_hours="0").json["trial_hours"],3)
            self.assertEqual(self.call(trial_hours="4").json["status"], "unavailable")
            self.assertEqual(old.get().to_dict(),original)
            self.supplier.assert_called_once()
            ready=self.call(trial_hours="3").json
            self.assertEqual(ready["status"], "ready")
            self.assertEqual(self.call(trial_hours="3").json,ready)
            self.assertNotEqual(ready["order"],old_key)
            self.assertEqual(old.get().to_dict(),dict(original,replaced_by=ready["order"]))
            self.assertEqual(self.order()[1].get().to_dict()["replaces"],old_key)
            self.assertFalse(old_job.get().exists)
            self.assertEqual(self.supplier.call_count,2)
            self.api.assert_not_called()

    def test_founder_confirmed_manual_delivery_is_never_replaced(self):
        key, order, _ = self.reconcile_refused("done")
        self.assertEqual(self.call(action="status",trial_hours="0").json["status"],"manual")
        order.update(dict(expires_at=int(time.time())-1))
        self.assertEqual(self.call(trial_hours="3").json["status"],"used")
        self.supplier.assert_called_once()

    def test_retry_trial_cannot_reopen_twice(self):
        key, order, job = self.refused_trial()
        self.assertEqual(self.call(action="status").json["status"], "available")
        self.assertEqual(self.call().json["status"], "review")
        self.assertEqual(self.call(action="status").json["status"], "review")
        self.assertEqual(self.call().json["status"], "review")
        self.assertFalse(job.get().exists)
        self.assertEqual(self.supplier.call_count, 2)

    def test_retry_trial_rejects_mismatched_scope_or_ambiguous_order(self):
        key, order, job = self.refused_trial()
        original = order.get().to_dict()
        now = int(time.time())
        scope = os.environ["IVEPLAY_RETRY_TRIAL"].split(":")[1]
        for config in ("", str(now-1)+":"+scope, str(now+73*3600)+":"+scope, str(now+900)+":"+"0"*64):
            with patch.dict(os.environ, IVEPLAY_RETRY_TRIAL=config):
                self.assertEqual(self.call(action="status").json["status"], "review")
                self.assertEqual(self.call().json["status"], "review")
        for changes in (dict(sigma_http=500),dict(sigma_http=201),dict(sigma_step="response"),
                        dict(sigma_error="transport"),dict(sigma_state="issuing"),dict(sigma_cost=1),
                        dict(sigma_customer="already"),dict(sigma_expiry=now+10),dict(paid=True),
                        dict(created_at=now-73*3600)):
            order.set({**original, **changes})
            self.assertEqual(self.call().json["status"], "review")
        order.set(original)
        guard = next(self.db.collection("stream_desks").document(self.owner).collection("sigma_claims").stream())
        guard.reference.update(dict(order="f"*32))
        self.assertEqual(self.call().json["status"], "review")
        self.assertFalse(job.get().exists)
        self.supplier.assert_called_once()

    def test_no_unsafe_plan_or_empty_wallet(self):
        self.trial["credits"]=1
        self.assertEqual(self.call().json["status"],"unavailable")
        self.balance.return_value=dict(status="connected",credits=0)
        self.assertEqual(self.call(kind="calendar",email=EMAIL).json["status"],"unavailable")
        self.api.assert_not_called()
        self.supplier.assert_not_called()

    def test_notification_schedules_check_only(self):
        key,order,job=self.pix()
        due=job.get().to_dict()["due"]
        self.assertFalse(auto.wake(self.db,OID,"789"))
        self.assertEqual(job.get().to_dict()["due"],due)
        self.assertTrue(auto.wake(self.db,OID,"123"))
        self.assertLess(job.get().to_dict()["due"],due)
        auto.advance(self.db,key)
        self.assertEqual(order.get().to_dict()["stage"],"pix")
        self.supplier.assert_not_called()

    def test_retry_reuses_idempotency_key(self):
        self.data.update(kind="calendar")
        def first(path,payload=None,key=None):
            if path=="/v1/orders":
                self.creations.append(key)
                raise TimeoutError()
            return self.provider(path,payload,key)
        self.api.side_effect=first
        self.assertEqual(self.call(email=EMAIL).json["status"],"resume")
        self.api.side_effect=self.provider
        self.assertEqual(self.call(email=EMAIL).json["status"],"pix")
        self.assertEqual(len(self.creations),2)
        self.assertEqual(len(set(self.creations)),1)
        self.supplier.assert_not_called()

    def test_payment_requires_matching_amount(self):
        key,order,job=self.pix()
        self.status="paid"
        def wrong(path,payload=None,key=None):
            result=self.provider(path,payload,key)
            if path=="/v1/payments/456":
                result["transaction_amount"]="5.00"
            return result
        self.api.side_effect=wrong
        job.update({"due":0})
        auto.advance(self.db,key)
        self.assertEqual(order.get().to_dict()["stage"],"review")
        self.supplier.assert_not_called()

    def test_server_disables_pix_when_configuration_missing(self):
        with patch.dict(os.environ,MP_PRODUCTION_SELLER_ID=""):
            self.assertEqual(self.call(action="status",kind="calendar").json["status"],"unavailable")
            self.assertEqual(self.call(email=EMAIL,kind="calendar").json["status"],"unavailable")
        self.api.assert_not_called()
        self.supplier.assert_not_called()

    def test_inspect_ambiguous_result_does_not_issue(self):
        import stream_inspection
        self.supplier.side_effect=TimeoutError()
        self.assertEqual(self.call().json["status"],"review")
        key,order,job=self.order()
        before=order.get().to_dict()
        start=before["sigma_started"]
        data=dict(package_id=before["sigma_package"],created_at=start, expires_at=start+14400,
                  is_trial="YES",status="ACTIVE",connections=1,username="never-log",password="private-key")
        with patch("sigma_fsplay._send",return_value=({"data":[data]},{})) as read, \
             self.assertLogs("stream_inspection",level="WARNING") as logs:
            stream_inspection.inspect_trial(self.db,self.owner,self.data["id"],"pro",self.data["mac"])
        read.assert_called_once_with("/customers?page=1&per_page=25")
        self.assertIn("same_package=True",str(logs.output))
        for sensitive in ("never-log","private-key",self.data["mac"],self.data["id"]):
            self.assertNotIn(sensitive,str(logs.output))
        self.supplier.assert_called_once()
        self.assertEqual(before,order.get().to_dict())

    def test_preflight_cooldown_requeues_only_after_definite_refusal(self):
        import sigma_fsplay
        self.supplier.side_effect=sigma_fsplay.SigmaError("cooldown")
        self.assertEqual(self.call().json["status"],"preparing")
        key,order,job=self.order()
        self.assertTrue(job.get().exists)
        self.supplier.side_effect=self.issue
        job.update(dict(due=0))
        self.assertEqual(self.call(action="status").json["status"],"ready")
        self.assertEqual(self.supplier.call_count,2)

    def test_paid_duration_hold_diagnostic_does_not_release_or_create(self):
        import stream_inspection
        from sigma_fsplay import CustomerRecord
        key, order, job = self.pix()
        now = int(time.time())
        bad = dict(self.issue(self.month, False), created_at=datetime.fromtimestamp(now,timezone.utc).isoformat(),
                   expires_at=datetime.fromtimestamp(now+86400,timezone.utc).isoformat())
        self.supplier.side_effect = None
        self.supplier.return_value = CustomerRecord(bad, 200)
        self.status = "paid"
        job.update({"due":0})
        auto.advance(self.db,key)
        with patch("sigma_fsplay._send",return_value=({"data":bad},{})) as get:
            for _ in range(3):
                self.assertEqual(self.call(action="status").json["status"],"paid")
                job.update(dict(due=0))
                auto.advance(self.db,key)
            self.assertEqual(get.call_count,3)
        self.assertFalse(job.get().exists)
        row = order.get().to_dict()
        self.assertTrue(stream_inspection.paid_duration_hold(row))
        self.assertEqual(row["sigma_review_id"],bad["id"])
        self.assertNotIn("secret",str(row))
        self.assertEqual(self.call(action="status").json["status"],"review")
        self.supplier.assert_called_once()

    def legacy_paid_hold(self):
        from google.cloud import firestore
        from sigma_fsplay import CustomerRecord
        key, order, job = self.pix()
        now = int(time.time())
        customer = dict(self.issue(self.month, False), created_at=datetime.fromtimestamp(
            now, timezone.utc).isoformat())
        end = int(datetime.fromisoformat(customer["expires_at"]).timestamp())
        self.supplier.side_effect = None
        self.supplier.return_value = CustomerRecord(customer, 200)
        self.status = "paid"
        job.update({"due":0})
        with patch("sigma_issue.calendar_expiry",return_value=False):
            auto.advance(self.db,key)
        order.update(dict(sigma_review_id=firestore.DELETE_FIELD, sigma_review_server=firestore.DELETE_FIELD,
                          sigma_started=now-2))
        # A pre-upgrade response did not retain any trusted customer ID.
        job.update(dict(due=0))
        auto.advance(self.db,key)
        self.assertFalse(job.get().exists)
        suffix = self.data["mac"].replace(":","")[-4:]
        return key, order, customer, f"{now}/{suffix}/{end}"

    def test_verified_legacy_recovery_only_delivers_once_to_original_player(self):
        from stream_recovery import recover
        import base64
        from cryptography.hazmat.primitives.asymmetric import padding
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        key, order, customer, confirmation = self.legacy_paid_hold()
        with patch("sigma_fsplay._send",return_value=({"data":[customer]},{})) as get, \
                self.assertLogs("stream_recovery") as logs:
            self.assertTrue(recover(self.db,confirmation))
            self.assertFalse(recover(self.db,confirmation))
        get.assert_called_once_with("/customers?page=1&per_page=25")
        self.assertNotIn(self.data["mac"],str(logs.output))
        self.assertNotIn("secret",str(logs.output))
        self.assertTrue(order.get().get("review_recovered_at"))
        self.assertEqual(self.call(key="0"*64,action="status").status_code,400)
        result = self.call(action="status").json
        self.assertEqual(result["status"],"ready")
        self.assertEqual(result["order"],key)
        raw = base64.b64decode(result["sealed"])
        aes = self.private.decrypt(raw[:256], padding.OAEP(
            mgf=padding.MGF1(hashes.SHA1()), algorithm=hashes.SHA256(), label=None))
        self.assertEqual(AESGCM(aes).decrypt(raw[256:268],raw[268:],key.encode()).decode(),customer["m3u_url"])
        self.supplier.assert_called_once()
        self.assertEqual(len(self.creations),1)

    def test_no_recovery_with_uncertain_proof_or_device(self):
        from stream_recovery import recover
        key, order, customer, confirmation = self.legacy_paid_hold()
        before = order.get().to_dict()
        when, suffix, end = confirmation.split("/")
        wrong = "ABCD" if suffix != "ABCD" else "0123"
        with patch("sigma_fsplay._send",return_value=({"data":[customer]},{})) as get:
            self.assertFalse(recover(self.db, f"{when}/{wrong}/{end}"))
            self.assertFalse(recover(self.db, f"{int(when)-90000}/{suffix}/{end}"))
            self.status="refund"
            self.assertFalse(recover(self.db,confirmation))
            get.assert_not_called()
            self.status="paid"
            self.assertFalse(recover(self.db, f"{when}/{suffix}/{int(end)+1}"))
            get.return_value = ({"data":[customer,dict(customer,id="other")]},{})
            self.assertFalse(recover(self.db,confirmation))
            get.return_value = ({"data":[customer]}, {})
            self.doc.update({"blocked":True})
            self.assertFalse(recover(self.db,confirmation))
            self.doc.update({"blocked":False})
            other = center.orders(self.db,self.owner).document("f"*32)
            other.set(dict(sigma_customer=customer["id"]))
            self.assertFalse(recover(self.db,confirmation))
            other.update(dict(sigma_customer="another"))
            self.db.collection("stream_pix_receipts").document("456").update(dict(cents=1))
            self.assertFalse(recover(self.db,confirmation))
        self.assertEqual(order.get().to_dict(),before)
        self.assertEqual(self.call(action="status").json["status"],"review")
        self.supplier.assert_called_once()
        self.assertEqual(len(self.creations),1)

    def paid_missing_link(self, product="pro"):
        from sigma_fsplay import CustomerRecord
        if product!="pro":
            self.create(product)
            self.data["flow"]="auto1"
        key, order, job = self.pix()
        full = dict(self.issue(self.month,False),created_at=datetime.now(timezone.utc).isoformat())
        self.supplier.side_effect = None
        self.supplier.return_value = CustomerRecord(dict(full,m3u_url=None),201)
        self.status="paid"
        job.update(dict(due=0))
        auto.advance(self.db,key)
        self.assertEqual(self.call(action="status").json["status"],"paid")
        self.assertEqual(order.get().get("sigma_review_id"),full["id"])
        self.assertEqual(job.get().get("read_attempts"),0)
        return key,order,job,full

    def check_auto_delivery(self,product):
        key,order,job,customer = self.paid_missing_link(product)
        with patch("sigma_fsplay._send",side_effect=[TimeoutError(),({"data":customer},{})]) as get:
            job.update(dict(due=0))
            auto._process_due(self.db,self.app)
            self.assertEqual(job.get().get("read_attempts"),1)
            job.update(dict(due=0))
            with ThreadPoolExecutor(3) as pool:
                list(pool.map(lambda _:auto.advance(self.db,key),range(3)))
            self.assertEqual(get.call_count,2)
            for call in get.call_args_list:
                self.assertEqual(call.args,("/customers/user",))
                self.assertFalse(call.kwargs)
        self.assertFalse(job.get().exists)
        self.assertEqual(order.get().get("state"),"done")
        self.assertTrue(order.get().get("review_recovered_at"))
        self.assertFalse(self.db.collection("stream_order_reviews").document(key).get().exists)
        self.assertEqual(self.call(action="status",key="f"*64).status_code,400)
        response = self.call(action="status").json
        self.assertEqual((response["status"],response["order"]),("ready",key))
        self.assertEqual(self.call(email=EMAIL).json,response)
        self.assertNotIn("secret",str([response,order.get().to_dict()]))
        self.supplier.assert_called_once()
        self.assertEqual(len(self.creations),1)

    def test_redelivery_original(self):
        self.check_auto_delivery("original")

    def test_redelivery_pro(self):
        self.check_auto_delivery("pro")

    def test_redelivery_premium(self):
        self.check_auto_delivery("premium")

    def test_redelivery_ultra_hd(self):
        self.check_auto_delivery("ultra_hd")

    def test_redelivery_refuses_other_record_wrong_plan_or_refund(self):
        key,order,job,customer = self.paid_missing_link()
        with patch("sigma_fsplay._send") as get:
            for attempt,changes in enumerate([dict(id="wrong"),dict(package_id="other"),{}]):
                if attempt==2:
                    self.status="refund"
                get.return_value = ({"data":dict(customer,**changes)},{})
                job.update(dict(due=0))
                auto.advance(self.db,key)
        self.assertEqual(self.call(action="status").json["status"],"review")
        self.supplier.assert_called_once()
        self.assertEqual(len(self.creations),1)
        self.assertNotIn("sealed",mobile.mobile.mailbox(self.db,self.data["id"],"calendar").get().to_dict())

    def test_redelivery_rechecks_original_installation_receipt_and_claim(self):
        key,order,job,customer = self.paid_missing_link()
        receipt = self.db.collection("stream_pix_receipts").document("456")
        box = mobile.mobile.mailbox(self.db,self.data["id"],"calendar")
        guard = self.db.collection("stream_desks").document(self.owner).collection(
            "sigma_claims").document(job.get().get("guard"))
        with patch("sigma_fsplay._send",return_value=({"data":customer},{})):
            for ref,field,value in [(receipt,"cents",1),(guard,"order","another"),(box,"binding","f"*64)]:
                old = ref.get().get(field)
                ref.update({field:value})
                job.update(dict(due=0))
                auto.advance(self.db,key)
                ref.update({field:old})
                self.assertNotIn("sealed",box.get().to_dict())
        self.assertEqual(self.call(action="status").json["status"],"review")
        self.supplier.assert_called_once()

    def test_ambiguous_paid_post_never_retried_or_guessed(self):
        key,order,job=self.pix()
        self.status="paid"
        self.supplier.side_effect=TimeoutError()
        job.update(dict(due=0))
        with patch("sigma_fsplay._send") as get:
            auto.advance(self.db,key)
            self.assertEqual(self.call(action="status").json["status"],"review")
            self.assertEqual(self.call(email=EMAIL).json["status"],"review")
            get.assert_not_called()
        self.supplier.assert_called_once()
        self.assertEqual(len(self.creations),1)
