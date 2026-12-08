"""Scripted roles for the discount task: offline demo, fault scenarios and engine tests."""
from pathlib import Path

from four_roles.roles import on_first_attempt

FIXED = '''"""Order pricing. Money is integer cents."""

DISCOUNT_THRESHOLD_CENTS = 10000
DISCOUNT_PERCENT = 10


def discounted_total(total_cents: int) -> int:
    """Orders of $100 or more get 10% off."""
    if total_cents >= DISCOUNT_THRESHOLD_CENTS:
        return total_cents - total_cents * DISCOUNT_PERCENT // 100
    return total_cents
'''

BARE_NUMBER = '''"""Order pricing. Money is integer cents."""


def discounted_total(total_cents: int) -> int:
    """Orders of $100 or more get 10% off."""
    if total_cents >= 10000:
        return total_cents - total_cents // 10
    return total_cents
'''

TESTS = '''import unittest

from shop.pricing import discounted_total


class DiscountContractTests(unittest.TestCase):
    def test_under_threshold_pays_full_price(self):
        self.assertEqual(discounted_total(5000), 5000)

    def test_just_under_threshold_pays_full_price(self):
        self.assertEqual(discounted_total(9999), 9999)

    def test_exactly_threshold_gets_discount(self):
        self.assertEqual(discounted_total(10000), 9000)

    def test_over_threshold_gets_discount(self):
        self.assertEqual(discounted_total(15000), 13500)

    def test_zero_stays_zero(self):
        self.assertEqual(discounted_total(0), 0)

    def test_returns_integer_cents(self):
        self.assertIs(type(discounted_total(10000)), int)
'''


def report(summary, findings=(), evidence=(), outcome="PASSED", repair_target="NONE", changed=(), blocking=()):
    return {"outcome": outcome, "summary": summary, "findings": list(findings), "evidence": list(evidence),
            "repair_target": repair_target, "blocking_issues": list(blocking), "changed_files": list(changed)}


def scout(packet: dict, work: Path) -> dict:
    return report("The comparison uses > where the contract says 'or more'; the threshold is a bare number.",
                  ["shop/pricing.py:6 `total_cents > 10000` excludes exactly 10000",
                   "shop/pricing.py:6 bare 10000 should be a named constant"],
                  ["Read shop/pricing.py", "Read tests_baseline/test_baseline.py"])


def builder(packet: dict, work: Path) -> dict:
    (work / "shop/pricing.py").write_text(FIXED)
    return report("Use >= against a named threshold constant.", evidence=["Edited shop/pricing.py"],
                  changed=["shop/pricing.py"])


def builder_bare_number(packet: dict, work: Path) -> dict:
    (work / "shop/pricing.py").write_text(BARE_NUMBER)
    return report("Use >= so exactly $100 qualifies.", evidence=["Edited shop/pricing.py"], changed=["shop/pricing.py"])


def qa(packet: dict, work: Path) -> dict:
    (work / "tests_qa/test_pricing.py").write_text(TESTS)
    return report("Six contract tests including the boundary and the type.",
                  evidence=["Wrote tests_qa/test_pricing.py from the contract"], changed=["tests_qa/test_pricing.py"])


def reviewer(packet: dict, work: Path) -> dict:
    diff = packet.get("diff_vs_template") or ""
    if "DISCOUNT_THRESHOLD_CENTS" not in diff:
        return report("The boundary is right, but the threshold is still a bare 10000 in the comparison; the contract "
                      "asks for a named constant.", ["shop/pricing.py: bare number in the comparison"],
                      ["Diff of shop/pricing.py", "Requirement: the threshold is a named constant"],
                      outcome="FAILED", repair_target="BUILDER")
    return report("Boundary fixed with >=, threshold named, tests cover the contract, checks passed.",
                  evidence=["Diff of shop/pricing.py", "tests_qa/test_pricing.py",
                            "Observed verification: baseline, acceptance, qa passed"])


BEHAVIOURS = {"SCOUT": scout, "BUILDER": builder, "QA": qa, "REVIEWER": reviewer}

SCENARIOS = {
    "magic-number": {"description": "Builder fixes the boundary but leaves a bare 10000; every check passes and only the "
                                    "Reviewer catches the unreviewable requirement, so Builder, QA and Reviewer run again",
                     "roles": {"BUILDER": on_first_attempt(builder_bare_number, builder)}},
}
