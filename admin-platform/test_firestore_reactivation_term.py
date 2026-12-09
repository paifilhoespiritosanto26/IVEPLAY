import unittest
from datetime import datetime, timezone

from firestore_reactivation_term import reactivation_term


def stamp(year, month, day):
    return int(datetime(year, month, day, 12, 30, tzinfo=timezone.utc).timestamp())


class ReactivationTermTests(unittest.TestCase):
    def test_all_twelve_periods(self):
        for months in range(1, 13):
            with self.subTest(months=months):
                index = months
                self.assertEqual(reactivation_term(stamp(2026, 1, 15), months),
                                 stamp(2026 + index // 12, index % 12 + 1, 15))

    def test_short_month_and_leap_year(self):
        self.assertEqual(reactivation_term(stamp(2026, 1, 31), 1), stamp(2026, 2, 28))
        self.assertEqual(reactivation_term(stamp(2028, 1, 31), 1), stamp(2028, 2, 29))
        self.assertEqual(reactivation_term(stamp(2028, 2, 29), 12), stamp(2029, 2, 28))

    def test_invalid_periods(self):
        for value in (0, -1, 13, True, 1.0, "1", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reactivation_term(stamp(2026, 1, 1), value)

    def test_invalid_bases(self):
        for value in (-1, True, 1.0, "1", None, 10**30):
            with self.subTest(value=value), self.assertRaises(ValueError):
                reactivation_term(value, 1)
