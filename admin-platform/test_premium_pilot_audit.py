"""Offline tests for the guarded PREMIUM identity audit."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from premium_pilot_audit import audit, PilotIdentityError
from firestore_devices import digest


class PremiumAuditTests(unittest.TestCase):
    def setUp(self):
        self.mac = "02:AA:BB:CC:DD:EE"
        self.ident = "a" * 32
        self.hashed = "b" * 64
        self.env = {"IVEPLAY_COMMERCIAL_PILOT_IDENTITY_CHECK_ENABLED": "yes"}
        self.source = Mock(project="iveplay", _database_string="projects/iveplay/databases/(default)")
        self.dest = Mock(project="iveplay-fbbac", _database_string="projects/iveplay-fbbac/databases/(default)")
        self.src = {
            ("system", "homologation_guard"): {"purpose":"iveplay-homologation", "project":"iveplay", "database":"(default)", "synthetic_data_only":True},
            ("device_macs", digest("premium:"+self.mac)): {"id":self.ident},
        }
        self.dst = {
            ("system", "commercial_guard"): {"purpose":"iveplay-commercial", "project":"iveplay-fbbac", "database":"(default)", "synthetic_data_only":False},
        }
        def lookup(client, collection, key):
            data = (self.src if client is self.source else self.dst).get((collection, key))
            snapshot = SimpleNamespace(exists=data is not None, to_dict=lambda: data)
            document = Mock()
            document.get.return_value = snapshot
            return document
        patches = (
            patch("premium_pilot_audit.ref", side_effect=lookup),
            patch("premium_pilot_audit.firestore.transactional", side_effect=lambda fn:fn),
            patch("premium_pilot_audit.verify_commercial_configuration", return_value=("iveplay-fbbac", "(default)")),
            patch("premium_pilot_audit._read_verified_identity", return_value=(self.ident,self.mac,self.hashed)),
        )
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def check(self, expected):
        self.assertEqual(audit(self.source,self.dest,self.mac,env=self.env), expected)

    def populate(self):
        self.dst.update({
            ("installations",self.ident): {"id":self.ident,"app":"premium","mac":self.mac,"key_hash":self.hashed,"owner_id":"seller","blocked":False},
            ("device_keys",digest("premium:"+self.hashed)): {"id":self.ident},
            ("device_macs",digest("premium:"+self.mac)): {"id":self.ident},
            ("commercial_mac_customers",self.ident): {"installation_id":self.ident,"seller_id":"seller","environment":"production","customer_id":"cus_test"},
        })

    def test_absent(self):
        self.check("commercial_records_absent")
        self.source.transaction.assert_called_with(read_only=True)
        self.dest.transaction.assert_called_with(read_only=True)

    def test_match(self):
        self.populate()
        self.check("commercial_identity_matches")

    def test_conflict(self):
        self.populate()
        self.dst[("device_macs",digest("premium:"+self.mac))] = {"id":"c"*32}
        self.check("commercial_identity_conflict")

    def test_customer_missing(self):
        self.populate()
        del self.dst[("commercial_mac_customers",self.ident)]
        self.check("commercial_customer_link_requires_review")

    def test_blocked(self):
        self.populate()
        self.dst[("installations",self.ident)]["blocked"] = True
        self.check("commercial_device_restricted")

    def test_private_missing(self):
        del self.src[("device_macs",digest("premium:"+self.mac))]
        self.check("private_mac_index_missing")
        self.dest.transaction.assert_not_called()

    def test_disabled(self):
        self.env.clear()
        with self.assertRaises(PilotIdentityError):
            audit(self.source,self.dest,self.mac,env=self.env)
        self.source.transaction.assert_not_called()
        self.dest.transaction.assert_not_called()


if __name__ == "__main__":
    unittest.main()
