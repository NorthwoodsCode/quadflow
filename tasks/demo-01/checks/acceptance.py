"""Acceptance for ticket 01: customer names are trimmed and blank names become Guest."""
import sys

sys.path.insert(0, sys.argv[2])
from acceptance_lib import call, cli, cli_case, finish, value_case  # noqa: E402

ROOT, SHARED = sys.argv[1], sys.argv[2]
TARGET = "shop.customers:display_name"
cases = [
    value_case("plain", call(ROOT, SHARED, TARGET, ["Ada Okafor"]), "Ada Okafor"),
    value_case("padded", call(ROOT, SHARED, TARGET, ["  Ada Okafor  "]), "Ada Okafor"),
    value_case("empty", call(ROOT, SHARED, TARGET, [""]), "Guest"),
    value_case("whitespace", call(ROOT, SHARED, TARGET, ["   "]), "Guest"),
    value_case("none", call(ROOT, SHARED, TARGET, [None]), "Guest"),
    cli_case("cli_padded", cli(ROOT, ["shop", "customers", "name", "  Ada  "]), "Ada\n"),
]
sys.exit(finish(cases))
