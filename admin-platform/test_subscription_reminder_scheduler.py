"""Deterministic scheduler tests without threads, network or real notifications."""
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
import subscription_reminder_scheduler as scheduler

FLAGS = {"IVEPLAY_INTERNAL_REMINDER_SCHEDULER":"yes",
         "IVEPLAY_SUBSCRIPTION_REMINDERS_ENABLED":"yes",
         "IVEPLAY_PRIVATE_PANEL_PREVIEW":"yes"}

class SchedulerTests(unittest.TestCase):
    def simulate(self, moments, outcomes, enabled=True):
        stop = Mock()
        stop.is_set.side_effect = [False]*len(moments)+[True]
        with patch.object(scheduler,"scheduler_enabled",return_value=enabled), patch.object(scheduler,"datetime") as clock, patch("run_subscription_reminders.main",side_effect=outcomes) as runner:
            clock.now.side_effect = moments
            scheduler.run_loop(stop)
            self.assertEqual(stop.wait.call_count,len(moments))
            return runner.call_count

    def test_disabled_by_default(self):
        with patch.dict("os.environ",{},clear=True):
            self.assertFalse(scheduler.scheduler_enabled())
            self.assertFalse(scheduler.start_scheduler())

    def test_explicit_flags_required(self):
        with patch.dict("os.environ",FLAGS,clear=True):
            self.assertTrue(scheduler.scheduler_enabled())
            for key in FLAGS:
                with patch.dict("os.environ",{key:"no"}):
                    self.assertFalse(scheduler.scheduler_enabled())

    def test_emulator_never_starts_live_scheduler(self):
        with patch.dict("os.environ",dict(FLAGS,FIRESTORE_EMULATOR_HOST="localhost:8080"),clear=True):
            self.assertFalse(scheduler.start_scheduler())

    def test_skipped_claim_retries_then_stops_for_day(self):
        now=datetime(2026,12,9,8,tzinfo=scheduler.ZONE)
        self.assertEqual(self.simulate([now+timedelta(minutes=5*i) for i in range(3)],[False,True]),2)

    def test_exception_retries(self):
        now=datetime(2026,12,9,8,tzinfo=scheduler.ZONE)
        self.assertEqual(self.simulate([now,now+timedelta(minutes=5)],[RuntimeError("simulated"),True]),2)

    def test_before_eight_and_next_day(self):
        now=datetime(2026,12,9,8,tzinfo=scheduler.ZONE)
        self.assertEqual(self.simulate([now-timedelta(minutes=5),now,now+timedelta(days=1)],[True,True]),2)

    def test_only_one_thread_per_process(self):
        with patch.dict("os.environ",FLAGS,clear=True), patch.object(scheduler,"_thread",None), patch.object(scheduler.threading,"Thread") as thread:
            thread.return_value.is_alive.return_value=True
            self.assertTrue(scheduler.start_scheduler())
            self.assertFalse(scheduler.start_scheduler())
            thread.return_value.start.assert_called_once()

if __name__=="__main__":
    unittest.main()
