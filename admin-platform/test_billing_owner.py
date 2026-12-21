import os
import unittest
from unittest.mock import patch
from billing_owner import is_founder_checkout

class BillingOwnerTest(unittest.TestCase):
    @patch.dict(os.environ, {"IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID": "root"})
    def test_match(self):
        lock={"account_id":"root"}
        self.assertTrue(is_founder_checkout("root",lock))
        for other in ("revenda","ROOT",None,""):
            self.assertFalse(is_founder_checkout(other,lock))
            self.assertFalse(is_founder_checkout("root",{"account_id":other}))
        self.assertFalse(is_founder_checkout("root",None))
        self.assertFalse(is_founder_checkout("revenda",{"account_id":"revenda"}))

    @patch.dict(os.environ, {"IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID": ""})
    def test_unconfigured(self):
        self.assertFalse(is_founder_checkout("",{"account_id":""}))
