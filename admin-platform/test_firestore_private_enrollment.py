import hashlib
import unittest
from firestore_private_enrollment import enrolled_key,enrolled_registration,validate_enrollment_hash

class PrivateEnrollmentTests(unittest.TestCase):
    def test_one_pro_identity(self):
        key="a"*64
        expected=hashlib.sha256(key.encode()).hexdigest()
        self.assertEqual(validate_enrollment_hash(expected),expected)
        self.assertTrue(enrolled_registration({"app":"pro","device_key":key},expected))
        self.assertFalse(enrolled_registration({"app":"premium","device_key":key},expected))
        self.assertFalse(enrolled_registration({"app":"pro","device_key":"b"*64},expected))
        self.assertFalse(enrolled_key(None,expected))
        self.assertFalse(enrolled_key("A"*64,expected))
        self.assertFalse(enrolled_registration({"app":"pro","device_key":key,"extra":1},expected))
    def test_invalid_configuration(self):
        for value in ("",None,"z"*64,"a"*63):
            with self.assertRaises(RuntimeError):
                validate_enrollment_hash(value)
