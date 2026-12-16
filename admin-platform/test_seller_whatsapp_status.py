"""Isolated tests for seller-specific support lookup in authenticated status."""
import unittest
from unittest.mock import Mock, patch

import firestore_devices as devices


class SellerWhatsAppStatusTests(unittest.TestCase):
    def _status(self, owner, phone, profile_owner=None):
        installation = {
            "id": "a" * 32,
            "mac": "02:12:34:56:78:90",
            "app": "premium",
            "owner_id": owner,
            "blocked": False,
            "license_kind": "paid",
            "expires_at": 2000000000,
            "trial_started_at": None,
        }
        db = Mock()
        db.transaction.return_value = Mock()
        profile = {"support_whatsapp": phone}
        seen = []

        def fake_ref(client, collection, key):
            seen.append((collection, key))
            result = Mock()
            result.get.return_value.to_dict.return_value = profile
            return result

        with patch.object(devices.firestore, "transactional", lambda f: f), \
             patch.object(devices, "authenticated_device", return_value=(None, installation)), \
             patch.object(devices, "ref", side_effect=fake_ref), \
             patch.object(devices, "_hosted_sandbox_test_state", side_effect=lambda *args: args[-1]), \
             patch.object(devices.time, "time", return_value=1800000000):
            response = devices.status(db, "a" * 32, "secret")
        return response, seen

    def test_contact_comes_only_from_authenticated_owner(self):
        response, seen = self._status("b" * 32, "5527981023984")
        self.assertEqual(response["seller_support_whatsapp"], "5527981023984")
        self.assertEqual(seen, [("seller_profiles", "b" * 32)])

    def test_unlinked_device_never_gets_founder_fallback(self):
        response, seen = self._status(None, "5527981023984")
        self.assertNotIn("seller_support_whatsapp", response)
        self.assertEqual(seen, [])

    def test_invalid_phone_is_not_returned(self):
        for phone in ("27981023984", "5511000000000", "https://wa.me/5527981023984", None):
            with self.subTest(phone=phone):
                response, _ = self._status("b" * 32, phone)
                self.assertNotIn("seller_support_whatsapp", response)

    def test_other_seller_receives_only_own_profile(self):
        response, seen = self._status("c" * 32, "5511987654321")
        self.assertEqual(response["seller_support_whatsapp"], "5511987654321")
        self.assertEqual(seen, [("seller_profiles", "c" * 32)])


if __name__ == "__main__":
    unittest.main()
