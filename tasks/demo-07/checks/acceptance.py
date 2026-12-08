"""Acceptance for ticket 07: the loyalty table in code and in the spec, row for row."""
import re
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[2])
from acceptance_lib import call, finish, value_case  # noqa: E402

ROOT, SHARED = sys.argv[1], sys.argv[2]
TARGET = "shop.pricing:loyalty_tier"
cases = [value_case(name, call(ROOT, SHARED, TARGET, [spend]), expected) for name, spend, expected in (
    ("bronze", 0, ["bronze", 0]), ("silver", 50_000, ["silver", 2]), ("gold", 200_000, ["gold", 5]),
    ("platinum", 500_000, ["platinum", 8]), ("platinum_above", 1_234_567, ["platinum", 8]))]

spec_rows = []
for line in (Path(ROOT) / "docs/SPEC.md").read_text().splitlines():
    match = re.fullmatch(r"\|\s*(\d+)\s*\|\s*([a-z]+)\s*\|\s*(\d+)\s*\|", line.strip())
    if match:
        spec_rows.append([int(match.group(1)), match.group(2), int(match.group(3))])
code_rows = call(ROOT, SHARED, "shop.pricing:tier_table", [])
cases.append({"name": "spec_matches_code", "expected": spec_rows, "observed": code_rows,
              "passed": "error" not in code_rows and code_rows.get("value") == spec_rows and bool(spec_rows)})
sys.exit(finish(cases))
