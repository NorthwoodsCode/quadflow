"""Acceptance for ticket 09: the pick list walks the warehouse in order."""
import sys

sys.path.insert(0, sys.argv[2])
from acceptance_lib import cli, cli_case, finish  # noqa: E402

ROOT = sys.argv[1]
cases = [
    cli_case("ord_1003", cli(ROOT, ["shop", "picklist", "ORD-1003"]),
             "FILTER-05 x2\nSPOON-03 x4\nTEA-02 x3\nKETTLE-01 x1\nMUG-01 x1\n"),
    cli_case("ord_1001", cli(ROOT, ["shop", "picklist", "ORD-1001"]), "TEA-02 x1\nMUG-01 x2\n"),
    cli_case("unknown_order", cli(ROOT, ["shop", "picklist", "ORD-9999"]), expected_exit=2),
]
sys.exit(finish(cases))
