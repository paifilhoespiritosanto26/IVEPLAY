import os
import unittest
from unittest.mock import patch, Mock
from firestore_streaming_data_copy import copy_streaming_records

class StreamingCopyGuardTests(unittest.TestCase):
    def test_requires_emulator(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                copy_streaming_records(Mock(project="demo-iveplay"))

    def test_requires_disposable_project(self):
        with patch.dict(os.environ, {"FIRESTORE_EMULATOR_HOST":"localhost:8080"}):
            with self.assertRaises(RuntimeError):
                copy_streaming_records(Mock(project="production"))


@unittest.skipUnless(os.environ.get("FIRESTORE_EMULATOR_HOST"), "Requires emulator")
class StreamingCopyIntegrationTests(unittest.TestCase):
    def setUp(self):
        import uuid
        from google.cloud import firestore
        self.client = firestore.Client(project="demo-iveplay-" + uuid.uuid4().hex[:12])

    def tearDown(self):
        for collection in self.client.collections():
            for doc in collection.list_documents():
                doc.delete()
        self.client.close()

    def test_copy_preserve_conflict_and_repeat(self):
        from firestore_streaming_data_copy import COLLECTIONS
        for source, target in COLLECTIONS:
            a = self.client.collection(source)
            b = self.client.collection(target)
            a.document("new").set({"owner_id": "seller", "expires_at": 12345})
            a.document("conflict").set({"owner_id": "seller"})
            b.document("conflict").set({"owner_id": "other"})
        first = copy_streaming_records(self.client)
        second = copy_streaming_records(self.client)
        for source, target in COLLECTIONS:
            self.assertEqual(first[target], {"copied": 1, "unchanged": 0, "conflicts": 1})
            self.assertEqual(second[target], {"copied": 0, "unchanged": 1, "conflicts": 1})
            a = self.client.collection(source)
            b = self.client.collection(target)
            self.assertEqual(a.document("new").get().to_dict(), b.document("new").get().to_dict())
            self.assertEqual(b.document("conflict").get().to_dict(), {"owner_id": "other"})
            self.assertEqual(a.document("conflict").get().to_dict(), {"owner_id": "seller"})
