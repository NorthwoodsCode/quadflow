import unittest

from shop.pricing import order_discount_cents


class DiscountBoundaryTests(unittest.TestCase):
    def test_under_threshold_pays_full_price(self):
        self.assertEqual(order_discount_cents(5000), 0)

    def test_just_under_threshold_pays_full_price(self):
        self.assertEqual(order_discount_cents(9999), 0)

    def test_exactly_threshold_gets_discount(self):
        self.assertEqual(order_discount_cents(10000), 1000)

    def test_over_threshold_gets_discount(self):
        self.assertEqual(order_discount_cents(15000), 1500)

    def test_zero_stays_zero(self):
        self.assertEqual(order_discount_cents(0), 0)
