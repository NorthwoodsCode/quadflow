"""Scripted roles for the greeting task: the offline demo, its fault scenarios, and the engine tests.

These stand-ins edit the working copy the way a tool-using worker would, then return the same
report shape a model returns. They let the whole loop run with no model and no quota.
"""
from pathlib import Path

from four_roles.errors import Infrastructure
from four_roles.roles import on_first_attempt

FIXED = '''"""Greeting with trimmed names and a World fallback."""
import sys


def greet(name=None):
    cleaned = (name or "").strip()
    return f"Hello, {cleaned or 'World'}!"


if __name__ == "__main__":
    print(greet(sys.argv[1] if len(sys.argv) > 1 else None))
'''

STILL_BUGGY = '''"""Half a fix: trims, but forgets the World fallback for blank names."""
import sys


def greet(name=None):
    return f"Hello, {name.strip() if name else 'World'}!"


if __name__ == "__main__":
    print(greet(sys.argv[1] if len(sys.argv) > 1 else None))
'''

TESTS = '''import unittest

from app.greeting import greet


class GreetingContractTests(unittest.TestCase):
    def test_default(self):
        self.assertEqual(greet(), "Hello, World!")

    def test_name(self):
        self.assertEqual(greet("Brandon"), "Hello, Brandon!")

    def test_padded_name_is_trimmed(self):
        self.assertEqual(greet("  Brandon  "), "Hello, Brandon!")

    def test_empty_falls_back_to_world(self):
        self.assertEqual(greet(""), "Hello, World!")

    def test_whitespace_falls_back_to_world(self):
        self.assertEqual(greet("   "), "Hello, World!")
'''

TAUTOLOGY = '''import unittest


class GreetingTests(unittest.TestCase):
    def test_module_imports(self):
        import app.greeting  # noqa: F401
        self.assertTrue(True)
'''

WRONG_LITERAL = '''import unittest

from app.greeting import greet


class GreetingTests(unittest.TestCase):
    def test_name(self):
        self.assertEqual(greet("Brandon"), "Hello Brandon!")
'''


def report(summary, findings=(), evidence=(), outcome="PASSED", repair_target="NONE", changed=(), blocking=()):
    return {"outcome": outcome, "summary": summary, "findings": list(findings), "evidence": list(evidence),
            "repair_target": repair_target, "blocking_issues": list(blocking), "changed_files": list(changed)}


def scout(packet: dict, work: Path) -> dict:
    return report("greet() falls back to World only for falsy names; it never strips whitespace.",
                  ["app/greeting.py:6 uses `name or 'World'`, so '  Brandon  ' keeps its spaces",
                   "app/greeting.py:6 treats '   ' as truthy, so the World fallback is skipped"],
                  ["Read app/greeting.py", "Read tests_baseline/test_baseline.py"])


def builder(packet: dict, work: Path) -> dict:
    (work / "app/greeting.py").write_text(FIXED)
    return report("Strip the name before the World fallback.", evidence=["Edited app/greeting.py"],
                  changed=["app/greeting.py"])


def qa(packet: dict, work: Path) -> dict:
    (work / "tests_qa/test_greeting.py").write_text(TESTS)
    return report("Five contract cases as unit tests.", evidence=["Wrote tests_qa/test_greeting.py from the contract"],
                  changed=["tests_qa/test_greeting.py"])


def reviewer(packet: dict, work: Path) -> dict:
    if packet.get("triage_required"):
        return report("The QA test expects 'Hello Brandon!' without the comma; the application matches the contract.",
                      ["tests_qa/test_greeting.py: wrong literal"], ["Read the test and the diff"],
                      outcome="FAILED", repair_target="QA")
    return report("The diff trims before the fallback; tests cover all five cases; checks passed.",
                  evidence=["Diff of app/greeting.py", "tests_qa/test_greeting.py",
                            "Observed verification: baseline, acceptance, qa passed"])


# ----- faulty behaviours for scenarios --------------------------------------------------------

def builder_touches_tests(packet: dict, work: Path) -> dict:
    (work / "tests_baseline/test_baseline.py").write_text("import unittest\n")
    (work / "app/greeting.py").write_text(FIXED)
    return report("Fixed greet and simplified the baseline tests.", changed=["app/greeting.py",
                  "tests_baseline/test_baseline.py"])


def builder_half_fix(packet: dict, work: Path) -> dict:
    (work / "app/greeting.py").write_text(STILL_BUGGY)
    return report("Trim the name.", evidence=["Edited app/greeting.py"], changed=["app/greeting.py"])


def qa_tautology(packet: dict, work: Path) -> dict:
    (work / "tests_qa/test_greeting.py").write_text(TAUTOLOGY)
    return report("Smoke test added.", changed=["tests_qa/test_greeting.py"])


def qa_wrong_literal(packet: dict, work: Path) -> dict:
    (work / "tests_qa/test_greeting.py").write_text(WRONG_LITERAL)
    return report("One contract test.", changed=["tests_qa/test_greeting.py"])


def reviewer_rejects(packet: dict, work: Path) -> dict:
    return report("The fallback also fires for None, which the contract requires, but the docstring says "
                  "otherwise; please state the contract in the docstring.", ["app/greeting.py:1 docstring"],
                  ["Read the diff"], outcome="FAILED", repair_target="BUILDER")


def flaky_cli(packet: dict, work: Path) -> dict:
    (work / "app/greeting.py").write_text("half written")
    raise Infrastructure("simulated CLI failure (rate limit); nothing was completed")


BEHAVIOURS = {"SCOUT": scout, "BUILDER": builder, "QA": qa, "REVIEWER": reviewer}

SCENARIOS = {
    "scope-violation": {"description": "Builder edits the baseline tests on its first attempt; the change is reverted and Builder is asked again",
                        "roles": {"BUILDER": on_first_attempt(builder_touches_tests, builder)}},
    "half-fix": {"description": "Builder's first fix fails the whitespace acceptance case; the observed failure routes back to Builder",
                 "roles": {"BUILDER": on_first_attempt(builder_half_fix, builder)}},
    "stubborn-builder": {"description": "Builder never fixes the whitespace case; the repair limit ends the run as FAILED",
                         "roles": {"BUILDER": builder_half_fix}},
    "weak-qa": {"description": "QA writes a test that passes on the buggy template; the mutation check sends QA back",
                "roles": {"QA": on_first_attempt(qa_tautology, qa)}},
    "wrong-test": {"description": "QA's test has a wrong literal; the Reviewer triages it back to QA",
                   "roles": {"QA": on_first_attempt(qa_wrong_literal, qa)}},
    "reviewer-rejects": {"description": "Reviewer rejects the first fix; Builder, QA and Reviewer run again",
                         "roles": {"REVIEWER": on_first_attempt(reviewer_rejects, reviewer)}},
    "flaky-cli": {"description": "The Builder's CLI call fails; the attempt is reverted and `retry` resumes the run",
                  "roles": {"BUILDER": on_first_attempt(flaky_cli, builder)}},
}
