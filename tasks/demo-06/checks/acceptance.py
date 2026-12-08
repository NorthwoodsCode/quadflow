"""Acceptance for ticket 06: alerts at or below the threshold."""
import sys

sys.path.insert(0, sys.argv[2])
from acceptance_lib import call, finish, value_case  # noqa: E402

ROOT, SHARED = sys.argv[1], sys.argv[2]
TARGET = "shop.notifications:low_stock_alerts"
cases = [value_case(name, call(ROOT, SHARED, TARGET, [stock, threshold]), expected) for name, stock, threshold, expected in (
    ("below", {"TEA-02": 1}, 5, ["low stock: TEA-02 (1 left)"]),
    ("at_threshold", {"SPOON-03": 2}, 2, ["low stock: SPOON-03 (2 left)"]),
    ("above", {"MUG-01": 9}, 5, []),
    ("sorted", {"TEA-02": 0, "FILTER-05": 1}, 2, ["low stock: FILTER-05 (1 left)", "low stock: TEA-02 (0 left)"]),
    ("zero_threshold", {"TEA-02": 0, "MUG-01": 1}, 0, ["low stock: TEA-02 (0 left)"]))]
sys.exit(finish(cases))
