import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def shop(*args):
    return subprocess.run([sys.executable, "-B", "-m", "shop", *args], capture_output=True, text=True,
                          cwd=ROOT, timeout=30)


class OrdersExportTests(unittest.TestCase):
    def test_export_exits_zero(self):
        self.assertEqual(shop("orders", "export").returncode, 0)

    def test_export_header(self):
        self.assertTrue(shop("orders", "export").stdout.startswith("order_id,customer,subtotal_cents\n"))

    def test_export_rows_are_sorted_with_cent_subtotals(self):
        lines = shop("orders", "export").stdout.splitlines()
        self.assertEqual(lines[1:], ["ORD-1001,Ada Okafor,3399", "ORD-1002,Theo Brandt,10249", "ORD-1003,Mara Quill,14642"])

    def test_list_still_works(self):
        self.assertIn("ORD-1002 Theo Brandt 10249", shop("orders", "list").stdout)
