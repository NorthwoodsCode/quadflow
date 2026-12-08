import unittest

from shop.pricing import loyalty_tier, order_discount_cents


class DiscountTests(unittest.TestCase):
    def test_small_order_pays_full_price(self):
        self.assertEqual(order_discount_cents(5000), 0)

    def test_large_order_gets_ten_percent(self):
        self.assertEqual(order_discount_cents(15000), 1500)


class LoyaltyTests(unittest.TestCase):
    def test_new_customer_is_bronze(self):
        self.assertEqual(loyalty_tier(0), ("bronze", 0))

    def test_silver_at_five_hundred_dollars(self):
        self.assertEqual(loyalty_tier(50_000), ("silver", 2))

    def test_gold_above_two_thousand_dollars(self):
        self.assertEqual(loyalty_tier(250_000), ("gold", 5))
