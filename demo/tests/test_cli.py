import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def shop(*args):
    return subprocess.run([sys.executable, "-B", "-m", "shop", *args], capture_output=True, text=True,
                          cwd=ROOT, timeout=30)


class CommandLineTests(unittest.TestCase):
    def test_customer_name(self):
        self.assertEqual(shop("customers", "name", "Ada Okafor").stdout, "Ada Okafor\n")

    def test_discount(self):
        self.assertEqual(shop("pricing", "discount", "15000").stdout, "1500\n")

    def test_orders_list(self):
        result = shop("orders", "list")
        self.assertEqual(result.returncode, 0)
        self.assertIn("ORD-1002 Theo Brandt 10249", result.stdout)

    def test_unknown_order_exits_two(self):
        self.assertEqual(shop("orders", "total", "ORD-9999").returncode, 2)
