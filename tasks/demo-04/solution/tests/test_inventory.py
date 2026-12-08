import unittest

from shop.inventory import InsufficientStock, reserve


class InventoryTests(unittest.TestCase):
    def test_reserve_reduces_stock(self):
        self.assertEqual(reserve({"MUG-01": 5}, "MUG-01", 2)["MUG-01"], 3)

    def test_reserve_does_not_change_the_input(self):
        stock = {"MUG-01": 5}
        reserve(stock, "MUG-01", 2)
        self.assertEqual(stock, {"MUG-01": 5})

    def test_reserve_refuses_to_oversell(self):
        with self.assertRaises(InsufficientStock):
            reserve({"MUG-01": 1}, "MUG-01", 2)
