"""The current Asaas transport is only authorized for the pinned founder."""
import os
import re


def is_founder_checkout(seller, lock):
    expected = os.getenv("IVEPLAY_INBOX_COMMERCIAL_FOUNDER_ID", "")
    return (bool(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", expected)) and seller == expected
            and lock == {"account_id": expected})
