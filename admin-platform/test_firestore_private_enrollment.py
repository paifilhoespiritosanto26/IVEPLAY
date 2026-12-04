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

    def test_scoped_request_shape(self):
        from firestore_private_enrollment import scoped_request_shape
        key = "a"*64
        auth = "Bearer "+key
        registration = {"app":"pro","device_key":key}
        recovery = {"app":"pro","mac":"02:11:22:33:44:55","recovery_code":"x"*43}
        self.assertTrue(scoped_request_shape("register",registration,""))
        self.assertTrue(scoped_request_shape("redeem_recovery",recovery,auth))
        for endpoint in ("status","trial","claim_code","offer","recovery_identity","issue_recovery"):
            self.assertTrue(scoped_request_shape(endpoint,None,auth))
            self.assertFalse(scoped_request_shape(endpoint,None,""))
        for data in (None, [], {**registration,"app":"premium"}, {**registration,"device_key":"A"*64}, {**registration,"extra":1}):
            self.assertFalse(scoped_request_shape("register",data,auth))
        for data in (None, [], {**recovery,"app":"premium"}, {**recovery,"mac":"invalid"}, {**recovery,"recovery_code":"x"*42}, {**recovery,"extra":1}):
            self.assertFalse(scoped_request_shape("redeem_recovery",data,auth))
        for header in (None,"", "Bearer "+"a"*63,"Bearer "+"A"*64,auth+" "):
            self.assertFalse(scoped_request_shape("redeem_recovery",recovery,header))
        self.assertFalse(scoped_request_shape("unknown",None,auth))
