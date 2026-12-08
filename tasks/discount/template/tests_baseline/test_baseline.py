import unittest

from shop.pricing import discounted_total


class BaselineTests(unittest.TestCase):
    def test_under_threshold_pays_full_price(self):
        self.assertEqual(discounted_total(5000), 5000)

    def test_well_over_threshold_gets_discount(self):
        self.assertEqual(discounted_total(15000), 13500)


if __name__ == "__main__":
    unittest.main()
