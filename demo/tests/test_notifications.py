import unittest

from shop.notifications import low_stock_alerts


class AlertTests(unittest.TestCase):
    def test_low_stock_is_reported(self):
        self.assertEqual(low_stock_alerts({"TEA-02": 1}, 5), ["low stock: TEA-02 (1 left)"])

    def test_healthy_stock_is_quiet(self):
        self.assertEqual(low_stock_alerts({"MUG-01": 9}, 5), [])
