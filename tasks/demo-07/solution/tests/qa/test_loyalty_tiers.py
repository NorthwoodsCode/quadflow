import unittest

from shop.pricing import loyalty_tier


class LoyaltyTierTests(unittest.TestCase):
    def test_bronze(self):
        self.assertEqual(loyalty_tier(0), ("bronze", 0))

    def test_silver(self):
        self.assertEqual(loyalty_tier(50_000), ("silver", 2))

    def test_gold(self):
        self.assertEqual(loyalty_tier(200_000), ("gold", 5))

    def test_platinum_at_threshold(self):
        self.assertEqual(loyalty_tier(500_000), ("platinum", 8))

    def test_platinum_above_threshold(self):
        self.assertEqual(loyalty_tier(1_234_567), ("platinum", 8))
