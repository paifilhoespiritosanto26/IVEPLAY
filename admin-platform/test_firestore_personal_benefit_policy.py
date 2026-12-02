import unittest
from firestore_personal_benefit_policy import APPS, personal_allowance

class PersonalBenefitPolicyTests(unittest.TestCase):
    def test_default_allowances(self):
        for role in ("chef_master", "ultra_master", "master_revenda"):
            self.assertEqual(sum(personal_allowance(role, app) for app in APPS), 4)
        for app in APPS:
            self.assertIsNone(personal_allowance("super_admin", app))

    def test_limits(self):
        self.assertEqual(personal_allowance("master_revenda", "pro", {"master_revenda":{"pro":0}}), 0)
        for value in (-1, True, "4"):
            with self.assertRaises(ValueError):
                personal_allowance("master_revenda", "pro", {"master_revenda":{"pro":value}})

    def test_excluded_products_and_roles(self):
        with self.assertRaises(ValueError):
            personal_allowance("super_admin", "cronosplay")
        with self.assertRaises(ValueError):
            personal_allowance("customer", "original")
