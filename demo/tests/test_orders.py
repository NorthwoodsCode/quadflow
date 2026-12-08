import unittest
from pathlib import Path

from shop.orders import find_order, load_orders

DATA = Path(__file__).resolve().parents[1] / "data/orders.json"


class OrderTests(unittest.TestCase):
    def test_sample_file_has_three_orders(self):
        self.assertEqual(len(load_orders(DATA)), 3)

    def test_subtotal_sums_the_lines(self):
        self.assertEqual(find_order(load_orders(DATA), "ORD-1002").subtotal_cents, 10249)

    def test_unknown_order_raises(self):
        with self.assertRaises(KeyError):
            find_order(load_orders(DATA), "ORD-9999")
