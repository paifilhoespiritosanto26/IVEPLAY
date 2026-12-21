import os
import time
import unittest
from unittest.mock import patch

import ultra_local_proof as u


class UltraProofTest(unittest.TestCase):
    def setUp(self):
        self.ident = os.urandom(16).hex()
        self.key = os.urandom(32).hex()

    @patch.dict(os.environ, {"FIRESTORE_EMULATOR_HOST": ""})
    def test_only_scoped_listener(self):
        self.assertFalse(u.forward(self.ident, self.key))
        with u._listen(self.ident) as fd:
            self.assertFalse(u.forward("b"*32, self.key))
            self.assertFalse(u.forward(self.ident, "invalid"))
            self.assertTrue(u.forward(self.ident, self.key))
            self.assertEqual(u._receive(fd, self.ident, int(time.time())+3), u.p._digest(self.key))
        self.assertFalse(os.path.exists(u._directory(self.ident)))

    def test_expired_and_malformed(self):
        with self.assertRaises(u.p.RecoveryError):
            u._receive(None, self.ident, 0)
        self.assertFalse(u.forward("../", self.key))

    def test_unrelated_key(self):
        with patch.object(u.p, "_row", return_value={"id": "other"}):
            with self.assertRaises(u.p.RecoveryError):
                u.inspect_trial(None, None, self.ident, "02:AA:AA:AA:AA:AA", u.p._digest(self.key))
