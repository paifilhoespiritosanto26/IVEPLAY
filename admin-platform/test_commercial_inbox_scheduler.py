import os
import unittest
from unittest.mock import Mock, patch
from flask import Flask
from commercial_inbox_scheduler import (
    CommercialInboxScheduler, REQUIRED, WEBHOOK_PATH, attach_commercial_runtime, defer_commercial_runtime,
)

class SchedulerTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ,{k:"yes" for k in REQUIRED},clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.client = Mock()
        self.clock = Mock(return_value=100)
        self.process = Mock(return_value={"status":"processed","cursors":{"verified":"a"*64}})
        self.worker = CommercialInboxScheduler(self.client,clock=self.clock,process=self.process)
        self.worker.thread = Mock()
        self.worker.thread.is_alive.return_value = True

    def test_disabled_does_not_process(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_WORKER_ENABLED":"no"}):
            self.assertFalse(self.worker.tick())
            self.assertFalse(self.worker.ready())
        self.process.assert_not_called()

    def test_retains_cursors_and_requires_recent_pass(self):
        self.assertFalse(self.worker.ready())
        self.assertTrue(self.worker.tick())
        self.assertTrue(self.worker.ready())
        self.worker.tick()
        self.process.assert_called_with(self.client,cursors={"verified":"a"*64},limit=10)
        self.clock.return_value = 281
        self.assertFalse(self.worker.ready())

    def test_failed_pass_marks_unready_without_losing_cursor(self):
        self.worker.tick()
        self.process.side_effect=RuntimeError("private")
        self.assertFalse(self.worker.tick())
        self.assertFalse(self.worker.ready())
        self.assertEqual(self.worker.cursors,{"verified":"a"*64})

    def test_stopped_or_dead_thread_is_unready(self):
        self.worker.tick()
        self.worker.thread.is_alive.return_value=False
        self.assertFalse(self.worker.ready())
        self.worker.thread.is_alive.return_value=True
        self.worker.stop.set()
        self.assertFalse(self.worker.ready())

    def test_mount_requires_opt_in(self):
        with patch.dict(os.environ,{"IVEPLAY_COMMERCIAL_SCHEDULER_ENABLED":"no"}), patch("commercial_inbox_scheduler.create_commercial_client") as factory:
            self.assertFalse(attach_commercial_runtime(Flask("disabled")))
            factory.assert_not_called()

    def test_failed_mount_closes_client(self):
        with patch("commercial_inbox_scheduler.create_commercial_client",return_value=self.client), patch("commercial_inbox_scheduler.attach_commercial_webhook",return_value=False):
            self.assertFalse(attach_commercial_runtime(Flask("failed")))
        self.client.close.assert_called_once()

    def test_webhook_retries_until_ready_panel_preserved(self):
        app=Flask("panel")
        app.add_url_rule("/health","health",lambda:"panel")
        app.add_url_rule(WEBHOOK_PATH,"webhook",lambda:"accepted",methods=["POST"])
        worker=Mock()
        worker.ready.return_value=False
        with patch("commercial_inbox_scheduler.create_commercial_client",return_value=self.client), patch("commercial_inbox_scheduler.CommercialInboxScheduler",return_value=worker), patch("commercial_inbox_scheduler.attach_commercial_webhook",return_value=True):
            self.assertTrue(attach_commercial_runtime(app))
            self.assertFalse(attach_commercial_runtime(app))
        http=app.test_client()
        self.assertEqual(http.get("/health").data,b"panel")
        self.assertEqual(http.post(WEBHOOK_PATH).status_code,503)
        worker.ready.return_value=True
        self.assertEqual(http.post(WEBHOOK_PATH).data,b"accepted")
        worker.start.assert_called_once()

    def test_emulator_never_starts(self):
        with patch.dict(os.environ,{"FIRESTORE_EMULATOR_HOST":"localhost:8080"}), patch("commercial_inbox_scheduler.create_commercial_client") as factory:
            self.assertFalse(attach_commercial_runtime(Flask("emulator")))
            factory.assert_not_called()


    def test_deferred_runtime_is_initialized_only_in_serving_pid(self):
        app = Flask("deferred")
        app.add_url_rule("/health", "health", lambda: "panel")
        with patch("commercial_inbox_scheduler.attach_commercial_runtime", return_value=True) as mount, patch("commercial_inbox_scheduler.os.getpid", return_value=100) as pid:
            self.assertTrue(defer_commercial_runtime(app))
            self.assertFalse(defer_commercial_runtime(app))
            mount.assert_not_called()
            pid.return_value = 101
            self.assertEqual(app.test_client().get("/health").data, b"panel")
            self.assertEqual(app.test_client().get("/health").data, b"panel")
            self.assertEqual(mount.call_count, 1)
            first = mount.call_args.args[0]
            pid.return_value = 102
            self.assertEqual(app.test_client().get("/health").data, b"panel")
            self.assertEqual(mount.call_count, 2)
            self.assertIsNot(first, mount.call_args.args[0])

    def test_deferred_runtime_failure_preserves_panel(self):
        app = Flask("deferred-failure")
        app.add_url_rule("/health", "health", lambda: "panel")
        with patch("commercial_inbox_scheduler.attach_commercial_runtime", side_effect=RuntimeError("private detail")), self.assertLogs("commercial_inbox_scheduler", level="WARNING") as logs:
            self.assertTrue(defer_commercial_runtime(app))
            self.assertEqual(app.test_client().get("/health").data, b"panel")
            self.assertEqual(app.test_client().post(WEBHOOK_PATH).status_code, 404)
        self.assertNotIn("private detail", " ".join(logs.output))

    def test_deferred_checkout_shares_only_explicit_extensions_for_current_pid(self):
        app = Flask("panel")
        app.add_url_rule("/health", "health", lambda: "panel")
        shared = {"stream_pix_wake": Mock(), "iveplay_catalog_client": Mock()}
        app.extensions.update(shared, panel_only=object())
        worker = "iveplay_commercial_scheduler"
        checkout = "iveplay_commercial_checkout"
        seen = []

        def mount(target):
            seen.append((dict(target.extensions), worker in app.extensions, checkout in app.extensions))
            target.extensions[worker] = Mock()
            target.extensions["iveplay_commercial_webhook_client"] = Mock()
            return True

        def browser(target):
            target.extensions[checkout] = Mock()
            return pid.return_value != 102

        with patch.dict(os.environ, IVEPLAY_COMMERCIAL_BROWSER_MOUNT_ENABLED="yes"), \
             patch("commercial_inbox_scheduler.os.getpid", return_value=101) as pid, \
             patch("commercial_inbox_scheduler.attach_commercial_runtime", side_effect=mount), \
             patch("commercial_checkout_mount.attach_commercial_checkout", side_effect=browser) as attach:
            self.assertTrue(defer_commercial_runtime(app))
            http = app.test_client()
            self.assertEqual(http.get("/health").data, b"panel")
            first = attach.call_args.args[0].extensions
            for key in (worker, checkout):
                self.assertIs(app.extensions[key], first[key])
            self.assertNotIn("iveplay_commercial_webhook_client", app.extensions)
            pid.return_value = 102
            self.assertEqual(http.get("/health").data, b"panel")
            self.assertNotIn(worker, app.extensions)
            self.assertNotIn(checkout, app.extensions)
            pid.return_value = 103
            self.assertEqual(http.get("/health").data, b"panel")
            for key in (worker, checkout):
                self.assertIsNot(app.extensions[key], first[key])
            self.assertEqual(seen, [(shared, False, False)] * 3)
