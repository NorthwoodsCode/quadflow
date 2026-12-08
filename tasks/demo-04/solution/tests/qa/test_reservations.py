import unittest

from shop.inventory import InsufficientStock, reserve


class ReservationContractTests(unittest.TestCase):
    def test_exact_stock_leaves_zero(self):
        self.assertEqual(reserve({"MUG-01": 2}, "MUG-01", 2), {"MUG-01": 0})

    def test_oversell_is_refused(self):
        with self.assertRaises(InsufficientStock):
            reserve({"MUG-01": 1}, "MUG-01", 2)

    def test_unknown_sku_is_refused(self):
        with self.assertRaises(InsufficientStock):
            reserve({}, "TEA-02", 1)

    def test_zero_quantity_is_rejected(self):
        with self.assertRaises(ValueError):
            reserve({"MUG-01": 1}, "MUG-01", 0)
