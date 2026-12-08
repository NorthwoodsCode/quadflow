"""Acceptance for ticket 03: refund rounding."""
import sys

sys.path.insert(0, sys.argv[2])
from acceptance_lib import call, error_case, finish, value_case  # noqa: E402

ROOT, SHARED = sys.argv[1], sys.argv[2]
TARGET = "shop.refunds:refund_cents"
cases = [value_case(name, call(ROOT, SHARED, TARGET, list(args)), expected, "int") for name, args, expected in
         (("third", (1000, 1, 3), 333), ("two_thirds", (1000, 2, 3), 667), ("half_up_small", (5, 1, 2), 3),
          ("half_up_large", (1001, 1, 2), 501), ("full", (1000, 3, 3), 1000), ("nothing", (1000, 0, 3), 0))]
cases.append(error_case("too_many", call(ROOT, SHARED, TARGET, [1000, 4, 3]), "ValueError"))
sys.exit(finish(cases))
