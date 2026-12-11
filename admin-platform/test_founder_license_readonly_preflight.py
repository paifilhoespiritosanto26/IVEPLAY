"""Unit tests for the read-only founder preflight (no Firebase credentials)."""
import unittest
from unittest.mock import MagicMock
from founder_license_readonly_preflight import inspect
from firestore_devices import digest

IDENT = "094ddd4021ae495eb6f1e8b5ee6b0a45"
MAC = "02:69:E2:51:8C:81"
KEY_HASH = "a" * 64

def client_with(row, mac_index=None, key_index=None):
    client = MagicMock()
    docs = {
        ("installations", IDENT): row,
        ("device_macs", digest("pro:" + MAC)): mac_index,
        ("device_keys", digest("pro:" + KEY_HASH)): key_index,
    }
    def collection(name):
        coll = MagicMock()
        def document(doc_id):
            doc = MagicMock()
            doc.get.return_value.to_dict.return_value = docs.get((name, doc_id))
            return doc
        coll.document.side_effect = document
        return coll
    client.collection.side_effect = collection
    return client

def valid_row():
    return {"id": IDENT, "app": "pro", "mac": MAC, "key_hash": KEY_HASH,
            "blocked": False, "owner_id": None, "license_kind": "trial"}

class ReadOnlyPreflightTests(unittest.TestCase):
    def test_valid_installation_passes_without_writes(self):
        client = client_with(valid_row(), {"id": IDENT}, {"id": IDENT})
        result = inspect(client, IDENT, MAC)
        self.assertTrue(result["ready"])
        self.assertFalse(any(call[0].endswith((".set", ".update", ".delete", ".create"))
                             for call in client.mock_calls))

    def test_wrong_mac_rejected(self):
        row = valid_row()
        row["mac"] = "02:11:22:33:44:55"
        self.assertFalse(inspect(client_with(row, {"id": IDENT}, {"id": IDENT}), IDENT, MAC)["ready"])

    def test_wrong_index_rejected(self):
        result = inspect(client_with(valid_row(), {"id": "wrong"}, {"id": IDENT}), IDENT, MAC)
        self.assertFalse(result["ready"])
        self.assertFalse(result["checks"]["mac_index_matches"])

    def test_paid_license_requires_review(self):
        row = valid_row()
        row["license_kind"] = "paid"
        self.assertFalse(inspect(client_with(row, {"id": IDENT}, {"id": IDENT}), IDENT, MAC)["ready"])

    def test_missing_installation(self):
        result = inspect(client_with(None), IDENT, MAC)
        self.assertFalse(result["found"])
        self.assertFalse(result["ready"])

if __name__ == "__main__":
    unittest.main()
