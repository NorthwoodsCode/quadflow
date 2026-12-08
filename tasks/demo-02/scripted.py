"""Scripted roles for ticket 02, with a Reviewer that insists on the named constant."""
from pathlib import Path

from four_roles.roles import on_first_attempt
from four_roles.scripted_support import report, solution_behaviours

HERE = Path(__file__).parent
BEHAVIOURS = solution_behaviours(HERE)
DEFAULT_REVIEWER = BEHAVIOURS["REVIEWER"]
BARE = (HERE / "solution/shop/pricing.py").read_text().replace(
    "DISCOUNT_THRESHOLD_CENTS = 10_000\n", "").replace("subtotal_cents >= DISCOUNT_THRESHOLD_CENTS", "subtotal_cents >= 10000").replace(
    '"""Orders of at least DISCOUNT_THRESHOLD_CENTS get DISCOUNT_PERCENT off the subtotal."""',
    '"""Orders of $100 or more get 10% off the subtotal."""')
assert "DISCOUNT_THRESHOLD_CENTS" not in BARE


def builder_bare_number(packet: dict, work: Path) -> dict:
    (work / "shop/pricing.py").write_text(BARE)
    return report("Use >= so exactly $100 qualifies.", evidence=["Edited shop/pricing.py"], changed=["shop/pricing.py"])


def reviewer(packet: dict, work: Path) -> dict:
    diff = packet.get("diff_vs_template") or ""
    if "DISCOUNT_THRESHOLD_CENTS" not in diff:
        return report("The boundary is right, but the comparison still uses a bare 10000; the ticket asks for a named "
                      "constant.", ["shop/pricing.py: bare number in the comparison"],
                      ["Diff of shop/pricing.py", "Requirement: named constant"], outcome="FAILED",
                      repair_target="BUILDER")
    return DEFAULT_REVIEWER(packet, work)


BEHAVIOURS["REVIEWER"] = reviewer
SCENARIOS = {
    "bare-number": {"description": "Builder fixes the boundary with a bare 10000; every check passes and only the "
                                   "Reviewer catches the named-constant requirement",
                    "roles": {"BUILDER": on_first_attempt(builder_bare_number, BEHAVIOURS["BUILDER"])}},
}
