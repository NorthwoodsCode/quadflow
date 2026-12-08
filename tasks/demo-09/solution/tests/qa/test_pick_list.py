import unittest

from shop.orders import Order, OrderLine
from shop.warehouse import Location, pick_list

LOCATIONS = {"FILTER-05": Location(1, 1), "SPOON-03": Location(1, 2), "TEA-02": Location(1, 2),
             "KETTLE-01": Location(2, 4), "MUG-01": Location(3, 1)}


def order(*skus):
    return Order("ORD-TEST", "Mara Quill", [OrderLine(sku, 1, 100) for sku in skus])


class PickListTests(unittest.TestCase):
    def test_aisle_comes_first(self):
        picked = pick_list(order("MUG-01", "TEA-02"), LOCATIONS)
        self.assertEqual([line.sku for line in picked], ["TEA-02", "MUG-01"])

    def test_shelf_breaks_aisle_ties(self):
        picked = pick_list(order("TEA-02", "FILTER-05"), LOCATIONS)
        self.assertEqual([line.sku for line in picked], ["FILTER-05", "TEA-02"])

    def test_sku_breaks_shelf_ties(self):
        picked = pick_list(order("TEA-02", "SPOON-03"), LOCATIONS)
        self.assertEqual([line.sku for line in picked], ["SPOON-03", "TEA-02"])

    def test_full_sample_order(self):
        picked = pick_list(order("TEA-02", "MUG-01", "FILTER-05", "KETTLE-01", "SPOON-03"), LOCATIONS)
        self.assertEqual([line.sku for line in picked], ["FILTER-05", "SPOON-03", "TEA-02", "KETTLE-01", "MUG-01"])
