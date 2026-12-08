"""Daily reminder lock tests; disposable Firestore emulator only."""
import os
import unittest
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo
from google.cloud import firestore
from subscription_reminder_daily_lock import claim_daily_run, renew_lease, finish_daily_run, LEASE_SECONDS

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires emulator")
class DailyReminderLockTests(unittest.TestCase):
    def setUp(self):
        self.client=firestore.Client(project="demo-reminder-"+uuid.uuid4().hex[:8])
        self.addCleanup(self.client.close)
        self.doc=self.client.collection("private_integrations").document("subscription_reminder_daily_v1")
        self.addCleanup(self.doc.delete)
        self.now=int(datetime(2026,12,8,8,tzinfo=ZoneInfo("America/Sao_Paulo")).timestamp())

    def test_before_eight(self):
        self.assertIsNone(claim_daily_run(self.client,self.now-1))
        self.assertFalse(self.doc.get().exists)

    def test_exclusive_claim(self):
        claim=claim_daily_run(self.client,self.now)
        self.assertIsNotNone(claim)
        self.assertIsNone(claim_daily_run(self.client,self.now+1))

    def test_completed_day_not_repeated(self):
        claim=claim_daily_run(self.client,self.now)
        self.assertTrue(finish_daily_run(self.client,claim,True,self.now+1))
        self.assertIsNone(claim_daily_run(self.client,self.now+2))
        self.assertIsNotNone(claim_daily_run(self.client,self.now+86400))

    def test_retry_after_failure(self):
        claim=claim_daily_run(self.client,self.now)
        self.assertTrue(finish_daily_run(self.client,claim,False,self.now+1))
        other=claim_daily_run(self.client,self.now+2)
        self.assertNotEqual(claim["owner"],other["owner"])

    def test_expired_owner_cannot_finish(self):
        first=claim_daily_run(self.client,self.now)
        later=self.now+LEASE_SECONDS
        second=claim_daily_run(self.client,later)
        self.assertIsNotNone(second)
        self.assertFalse(renew_lease(self.client,first,later))
        self.assertFalse(finish_daily_run(self.client,first,True,later))
        self.assertTrue(finish_daily_run(self.client,second,True,later+1))

    def test_heartbeat_extends_lease(self):
        claim=claim_daily_run(self.client,self.now)
        self.assertTrue(renew_lease(self.client,claim,self.now+100))
        self.assertIsNone(claim_daily_run(self.client,self.now+LEASE_SECONDS))
        self.assertTrue(finish_daily_run(self.client,claim,True,self.now+LEASE_SECONDS+1))

if __name__=="__main__":
    unittest.main()
