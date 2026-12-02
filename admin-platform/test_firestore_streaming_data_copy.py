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
