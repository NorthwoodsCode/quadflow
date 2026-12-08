"""Acceptance for ticket 04: stock never goes negative."""
import sys

sys.path.insert(0, sys.argv[2])
from acceptance_lib import call, cli, error_case, finish, value_case  # noqa: E402

ROOT, SHARED = sys.argv[1], sys.argv[2]
TARGET = "shop.inventory:reserve"
unchanged = call(ROOT, SHARED, "shop.inventory:reserve", [{"MUG-01": 5}, "MUG-01", 2])
oversell = cli(ROOT, ["shop", "inventory", "reserve", "TEA-02", "1"])
cases = [
    value_case("reduces", call(ROOT, SHARED, TARGET, [{"MUG-01": 5}, "MUG-01", 2]), {"MUG-01": 3}),
    value_case("exact", call(ROOT, SHARED, TARGET, [{"MUG-01": 2}, "MUG-01", 2]), {"MUG-01": 0}),
    error_case("oversell", call(ROOT, SHARED, TARGET, [{"MUG-01": 1}, "MUG-01", 2]), "InsufficientStock"),
    error_case("unknown_sku", call(ROOT, SHARED, TARGET, [{}, "TEA-02", 1]), "InsufficientStock"),
    error_case("zero_qty", call(ROOT, SHARED, TARGET, [{"MUG-01": 1}, "MUG-01", 0]), "ValueError"),
    # call.py reports the arguments after the call, so a reserve() that changed its input shows up here.
    {"name": "input_unchanged", "expected": {"MUG-01": 5}, "observed": unchanged,
     "passed": "error" not in unchanged and unchanged.get("args_after", [None])[0] == {"MUG-01": 5}},
    {"name": "cli_oversell", "expected": "exit 2, empty stdout, 'insufficient stock' on stderr",
     "cli_stdout": oversell["stdout"], "cli_stderr": oversell["stderr"], "cli_exit": oversell["exit"],
     "passed": oversell["exit"] == 2 and oversell["stdout"] == "" and "insufficient stock" in oversell["stderr"]},
]
sys.exit(finish(cases))
