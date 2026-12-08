"""Acceptance for ticket 05: CSV export, with the expected rows computed here from the data file."""
import json
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[2])
from acceptance_lib import cli, cli_case, finish  # noqa: E402

ROOT = sys.argv[1]
orders = json.loads((Path(ROOT) / "data/orders.json").read_text())
expected_rows = sorted(
    (o["order_id"], o["customer"], sum(line["qty"] * line["unit_price_cents"] for line in o["lines"])) for o in orders)
expected = "order_id,customer,subtotal_cents\n" + "".join(f"{i},{c},{s}\n" for i, c, s in expected_rows)
export = cli(ROOT, ["shop", "orders", "export"])
cases = [
    cli_case("export_runs", export, expected_exit=0),
    cli_case("header", export, stdout_contains="order_id,customer,subtotal_cents\n"),
    cli_case("rows", export, expected_stdout=expected),
    cli_case("list_still_works", cli(ROOT, ["shop", "orders", "list"]), stdout_contains="ORD-1002 Theo Brandt 10249"),
]
sys.exit(finish(cases))
