"""Scripted roles for ticket 09, with a Builder that sorts the order's lines in place."""
from pathlib import Path

from four_roles.roles import on_first_attempt
from four_roles.scripted_support import report, solution_behaviours

HERE = Path(__file__).parent
BEHAVIOURS = solution_behaviours(HERE)
DEFAULT_REVIEWER = BEHAVIOURS["REVIEWER"]
IMPURE = (HERE / "solution/shop/warehouse.py").read_text().replace(
    "    return sorted(order.lines, key=walking_order)\n",
    "    order.lines.sort(key=walking_order)\n    return order.lines\n").replace(
    "    Returns a new list; the order is not changed.\"\"\"\n", "    \"\"\"\n")


def builder_mutates_input(packet: dict, work: Path) -> dict:
    (work / "shop/warehouse.py").write_text(IMPURE)
    return report("Sort the lines by aisle, shelf and SKU.", evidence=["Edited shop/warehouse.py"],
                  changed=["shop/warehouse.py"])


def reviewer(packet: dict, work: Path) -> dict:
    diff = packet.get("diff_vs_template") or ""
    if ".sort(" in diff:
        return report("The walking order is right, but pick_list now sorts the order's own lines in place, so a "
                      "second call or any other reader sees a reordered order; the ticket requires a pure function.",
                      ["shop/warehouse.py: order.lines.sort(...) mutates the input"],
                      ["Diff of shop/warehouse.py", "Requirement: pick_list is pure"], outcome="FAILED",
                      repair_target="BUILDER")
    return DEFAULT_REVIEWER(packet, work)


BEHAVIOURS["REVIEWER"] = reviewer
SCENARIOS = {
    "mutates-input": {"description": "Builder produces the right order by sorting the order's lines in place; every "
                                     "check passes and only the Reviewer catches the purity requirement",
                      "roles": {"BUILDER": on_first_attempt(builder_mutates_input, BEHAVIOURS["BUILDER"])}},
}
