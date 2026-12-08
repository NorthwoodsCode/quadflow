"""Acceptance for ticket 02: the discount boundary."""
import sys

sys.path.insert(0, sys.argv[2])
from acceptance_lib import call, finish, value_case  # noqa: E402

ROOT, SHARED = sys.argv[1], sys.argv[2]
TARGET = "shop.pricing:order_discount_cents"
cases = [value_case(name, call(ROOT, SHARED, TARGET, [cents]), expected, "int") for name, cents, expected in
         (("under", 5000, 0), ("just_under", 9999, 0), ("exactly", 10000, 1000), ("over", 15000, 1500), ("zero", 0, 0))]
sys.exit(finish(cases))
