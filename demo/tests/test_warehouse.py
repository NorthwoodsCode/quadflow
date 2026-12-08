import unittest
from pathlib import Path

from shop.orders import find_order, load_orders
from shop.warehouse import load_locations, pick_list

ROOT = Path(__file__).resolve().parents[1]


class PickListTests(unittest.TestCase):
    def test_every_line_is_picked_once(self):
        order = find_order(load_orders(ROOT / "data/orders.json"), "ORD-1001")
        picked = pick_list(order, load_locations(ROOT / "data/locations.json"))
        self.assertEqual(sorted(line.sku for line in picked), ["MUG-01", "TEA-02"])
