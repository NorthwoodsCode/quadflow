import unittest

from shop.notifications import low_stock_alerts


class LowStockTests(unittest.TestCase):
    def test_below_threshold_alerts(self):
        self.assertEqual(low_stock_alerts({"TEA-02": 1}, 5), ["low stock: TEA-02 (1 left)"])

    def test_at_threshold_alerts(self):
        self.assertEqual(low_stock_alerts({"SPOON-03": 2}, 2), ["low stock: SPOON-03 (2 left)"])

    def test_above_threshold_is_quiet(self):
        self.assertEqual(low_stock_alerts({"MUG-01": 9}, 5), [])

    def test_alerts_are_sorted_by_sku(self):
        self.assertEqual(low_stock_alerts({"TEA-02": 0, "FILTER-05": 1}, 2),
                         ["low stock: FILTER-05 (1 left)", "low stock: TEA-02 (0 left)"])

    def test_zero_threshold(self):
        self.assertEqual(low_stock_alerts({"TEA-02": 0, "MUG-01": 1}, 0), ["low stock: TEA-02 (0 left)"])
