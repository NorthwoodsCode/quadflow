"""Scripted roles for ticket 07, with a Builder that changes the code but not the spec."""
from pathlib import Path

from four_roles.roles import on_first_attempt
from four_roles.scripted_support import report, solution_behaviours

HERE = Path(__file__).parent
BEHAVIOURS = solution_behaviours(HERE)


def builder_code_only(packet: dict, work: Path) -> dict:
    (work / "shop/pricing.py").write_text((HERE / "solution/shop/pricing.py").read_text())
    return report("Added the platinum tier to LOYALTY_TIERS.", evidence=["Edited shop/pricing.py"],
                  changed=["shop/pricing.py"])


SCENARIOS = {
    "spec-drift": {"description": "Builder adds the tier in code only; the spec_matches_code acceptance case fails "
                                  "and the observed evidence sends Builder back to update docs/SPEC.md too",
                   "roles": {"BUILDER": on_first_attempt(builder_code_only, BEHAVIOURS["BUILDER"])}},
}
