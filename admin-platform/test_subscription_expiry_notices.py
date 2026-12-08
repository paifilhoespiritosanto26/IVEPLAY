"""Reminder calendar and isolated Firestore tests; never send real push."""
import os
import unittest
import uuid
from datetime import datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo
from google.cloud import firestore
from subscription_expiry_notices import reminder_days, create_reminder

ZONE = ZoneInfo("America/Sao_Paulo")

class ReminderCalendarTests(unittest.TestCase):
    def test_calendar_day_not_elapsed_hours(self):
        now = datetime(2026,12,8,23,55,tzinfo=ZONE)
        expiry = datetime(2026,12,9,0,5,tzinfo=ZONE)
        self.assertEqual(reminder_days(expiry.timestamp(),now.timestamp()),1)

    def test_all_intervals(self):
        now = datetime(2026,12,8,8,tzinfo=ZONE)
        for days in (7,3,1,0):
            expiry=now+timedelta(days=days,hours=1)
            self.assertEqual(reminder_days(expiry.timestamp(),now.timestamp()),days)

@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"),"Requires emulator")
class ReminderDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.client=firestore.Client(project="demo-iveplay-reminder-tests")
        self.addCleanup(self.client.close)
        self.ident="test_"+uuid.uuid4().hex
        self.now=int(datetime(2026,12,8,8,tzinfo=ZONE).timestamp())
        self.sub=self.client.collection("reseller_subscriptions").document(self.ident)
        self.items=self.client.collection("notification_inboxes").document(self.ident).collection("items")
        self.addCleanup(self.sub.delete)
        self.addCleanup(self.clear_notices)

    def clear_notices(self):
        for doc in self.items.stream():
            doc.reference.delete()

    def check_interval(self,days):
        expiry=self.now+days*86400+3600
        self.sub.set({"account_id":self.ident,"paid_until":expiry})
        with patch("subscription_expiry_notices.auth.account_chain",return_value={self.ident:{"mode":"monthly","expires_at":expiry}}), patch("notification_fcm.send_notice",return_value={"sent":1}) as push:
            first=create_reminder(self.client,self.ident,self.now)
            second=create_reminder(self.client,self.ident,self.now)
            if days in (7,3,1,0):
                self.assertTrue(first)
                self.assertFalse(second)
                push.assert_called_once_with(self.client,self.ident,"renewals",notice_kind=f"expiry_{days}")
                notices=list(self.items.stream())
                self.assertEqual(len(notices),1)
                self.assertEqual(notices[0].to_dict()["category"],"renewals")
            else:
                self.assertFalse(first)
                self.assertFalse(second)
                push.assert_not_called()
                self.assertEqual(list(self.items.stream()),[])

    def test_due_today(self):
        self.check_interval(0)

    def test_one_day(self):
        self.check_interval(1)

    def test_three_days(self):
        self.check_interval(3)

    def test_seven_days(self):
        self.check_interval(7)

    def test_other_interval(self):
        self.check_interval(2)

    def test_renewed_subscription_skips_stale_notice(self):
        expiry=self.now+86400+3600
        self.sub.set({"account_id":self.ident,"paid_until":expiry})
        with patch("subscription_expiry_notices.auth.account_chain",return_value={self.ident:{"mode":"monthly","expires_at":expiry+30*86400}}), patch("notification_fcm.send_notice") as push:
            self.assertFalse(create_reminder(self.client,self.ident,self.now))
            push.assert_not_called()
            self.assertEqual(list(self.items.stream()),[])

if __name__=="__main__":
    unittest.main()
