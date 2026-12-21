import unittest
from resale_prices import credit_terms, validate_offer, MONTHLY
from firestore_permissions import CHILD_ROLES


class ResaleTests(unittest.TestCase):
    def test_monthly_tariffs_for_each_level(self):
        self.assertEqual(MONTHLY, dict(master_revenda=5000, ultra_master=10000, chef_master=15000))
        for seller, roles in CHILD_ROLES.items():
            for role in roles:
                price = MONTHLY[role]
                validate_offer(seller, role, "monthly", 30, price)
                for days, wrong in [(30, price-1), (30, price+1), (1, price)]:
                    with self.assertRaises(ValueError):
                        validate_offer(seller, role, "monthly", days, wrong)

    def test_founder(self):
        self.assertEqual(credit_terms("super_admin", 5)["total_price_cents"], 1000)
        for price in [199, 201, 250]:
            with self.assertRaises(ValueError):
                credit_terms("super_admin", 1, price)

    def test_resellers(self):
        for seller in ["chef_master", "ultra_master"]:
            for price in [250, 251, 350]:
                validate_offer(seller, "master_revenda", "credits", None, price)
                self.assertEqual(credit_terms(seller, 20, price)["total_price_cents"], price*20)
            for price in [0, 200, 249, True, 250.0]:
                with self.assertRaises(ValueError):
                    credit_terms(seller, 20, price)

    def test_last_level(self):
        self.assertFalse(CHILD_ROLES["master_revenda"])
        with self.assertRaises(ValueError):
            credit_terms("master_revenda", 1, 300)
