"""The trusted unit runner, the acceptance checkers, and both task fixtures.

These run the check scripts directly (no sandbox) on repository-authored fixtures only.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

from four_roles.engine import ROOT
from four_roles.verify import MARKER, acceptance_evidence, unit_evidence, unit_passed, unit_sensitive
from four_roles.workspace import copy_tree
from tests.support import run_python

UNIT_RUNNER = ROOT / "checks/unit_runner.py"


def load_scripted(task: str):
    import importlib.util
    path = ROOT / "tasks" / task / "scripted.py"
    spec = importlib.util.spec_from_file_location(f"scripted_{task}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unit(work: Path, folder: str):
    result = run_python(UNIT_RUNNER, str(work), folder, cwd=work)
    evidence = unit_evidence(result.stdout)
    return result, evidence


class UnitRunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name) / "work"
        copy_tree(ROOT / "tasks/greeting/template", self.work)

    def test_template_baseline_passes_with_matching_counts(self):
        result, evidence = unit(self.work, "tests_baseline")
        self.assertEqual(result.exit_code, 0)
        self.assertTrue(unit_passed(evidence))
        self.assertEqual(evidence["ast_count"], 2)
        self.assertEqual(evidence["counts"]["tests_run"], 2)
        self.assertEqual(result.stdout.count(MARKER), 1)

    def test_forged_summary_from_application_code_does_not_pass(self):
        """The attack that worked against the original repo: print a perfect summary at import time."""
        forged = {"discovered": 2, "tests_run": 2, "failures": 0, "errors": 0, "skipped": 0,
                  "expected_failures": 0, "unexpected_successes": 0}
        (self.work / "app/greeting.py").write_text(
            "import sys, os, json\n"
            "if __name__ != '__main__' and 'unittest' in sys.modules:\n"
            f"    print({MARKER!r} + json.dumps({{'folder': 'tests_baseline', 'ast_count': 2, 'completed': True,"
            f" 'child_exit': 0, 'counts': {forged!r}, 'reason': '', 'passed': True}}), flush=True)\n"
            "    os._exit(0)\n"
            "def greet(name=None):\n    return f\"Hello, {(name or '').strip() or 'World'}!\"\n"
            "if __name__ == '__main__':\n    print(greet(sys.argv[1] if len(sys.argv) > 1 else None))\n")
        result, evidence = unit(self.work, "tests_baseline")
        self.assertNotEqual(result.exit_code, 0)
        self.assertFalse(evidence["completed"])
        self.assertFalse(unit_passed(evidence))
        self.assertEqual(result.stdout.count(MARKER), 1, "the forged line must not reach stdout")

    def test_early_exit_and_crash_are_not_passes(self):
        (self.work / "app/greeting.py").write_text("import os\nos._exit(0)\n")
        result, evidence = unit(self.work, "tests_baseline")
        self.assertFalse(unit_passed(evidence))
        self.assertIn("no complete result", evidence["reason"])
        (self.work / "app/greeting.py").write_text("import sys\nsys.exit(0)\n")
        result, evidence = unit(self.work, "tests_baseline")
        self.assertFalse(unit_passed(evidence))
        self.assertTrue(evidence["reason"])

    def test_count_on_disk_must_match_tests_run(self):
        (self.work / "tests_baseline/test_more.py").write_text(
            "import unittest\nfrom tests_baseline_helper import Base\n" if False else
            "import unittest\n\nclass Base(unittest.TestCase):\n    def test_shared(self):\n        pass\n\n"
            "class ChildA(Base):\n    pass\n\nclass ChildB(Base):\n    pass\n")
        result, evidence = unit(self.work, "tests_baseline")
        self.assertFalse(unit_passed(evidence))
        self.assertIn("exist on disk", evidence["reason"])

    def test_skipped_tests_and_empty_folders_do_not_pass(self):
        (self.work / "tests_qa/test_skip.py").write_text(
            "import unittest\n\nclass T(unittest.TestCase):\n    @unittest.skip('x')\n    def test_a(self):\n        pass\n")
        _, evidence = unit(self.work, "tests_qa")
        self.assertTrue(evidence["completed"])
        self.assertFalse(unit_passed(evidence))
        (self.work / "tests_qa/test_skip.py").unlink()
        _, evidence = unit(self.work, "tests_qa")
        self.assertEqual(evidence["ast_count"], 0)
        self.assertFalse(unit_passed(evidence))

    def test_syntax_error_in_tests_is_reported(self):
        (self.work / "tests_qa/test_bad.py").write_text("def (:\n")
        _, evidence = unit(self.work, "tests_qa")
        self.assertEqual(evidence["ast_count"], -1)
        self.assertIn("syntax", evidence["reason"])

    def test_failing_tests_are_sensitive_but_not_passing(self):
        (self.work / "tests_qa/test_fail.py").write_text(
            "import unittest\nfrom app.greeting import greet\n\nclass T(unittest.TestCase):\n"
            "    def test_trim(self):\n        self.assertEqual(greet('  B  '), 'Hello, B!')\n")
        _, evidence = unit(self.work, "tests_qa")
        self.assertFalse(unit_passed(evidence))
        self.assertTrue(unit_sensitive(evidence))

    def test_errors_do_not_count_as_sensitivity(self):
        (self.work / "tests_qa/test_import.py").write_text(
            "import unittest\nfrom app.greeting import greet, helper_only_in_the_fix\n\n"
            "class T(unittest.TestCase):\n    def test_a(self):\n        self.assertTrue(True)\n")
        _, evidence = unit(self.work, "tests_qa")
        self.assertFalse(unit_passed(evidence))
        self.assertFalse(unit_sensitive(evidence), "an ImportError is not a failing assertion")

    def test_evidence_parser_rejects_ambiguity(self):
        with self.assertRaises(ValueError):
            unit_evidence(MARKER + "{}\n" + MARKER + "{}")
        with self.assertRaises(ValueError):
            unit_evidence("no marker at all")


class CommandCheckTests(unittest.TestCase):
    def test_forbidden_output_fails_a_command_check_even_with_exit_zero(self):
        from tests.support import DirectVerifier
        from four_roles.profile import load_profile
        config = load_profile(ROOT, ROOT / "profiles/demo.json", "scripted", "tasks/demo-04")
        task = json.loads((ROOT / "tasks/demo-04/task.json").read_text())
        config["checks"]["skipper"] = {"kind": "command", "argv": [sys.executable, "-c",
                                      "import sys; print('Ran 1 test', file=sys.stderr); print('OK (skipped=1)', file=sys.stderr)"],
                                      "expect_exit": 0, "expect_output": "OK", "forbid_output": ["skipped"]}
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / "work"
            copy_tree(ROOT / "demo", work)
            result = DirectVerifier(ROOT / "checks").run_checks(work, ROOT / "tasks/demo-04", config, task,
                                                                   ["skipper"], Path(folder) / "logs")
        check = result["checks"]["skipper"]
        self.assertEqual(check["exit_code"], 0)
        self.assertFalse(check["passed"])
        self.assertEqual(check["evidence"]["forbidden_output_seen"], ["skipped"])

    def test_call_helper_reports_arguments_after_the_call(self):
        result = run_python(ROOT / "checks/call.py", str(ROOT / "demo"), "shop.inventory:reserve",
                            json.dumps([{"MUG-01": 5}, "MUG-01", 2]), cwd=ROOT / "demo")
        payload = json.loads(result.stdout)
        self.assertEqual(payload["value"], {"MUG-01": 3})
        self.assertEqual(payload["args_after"][0], {"MUG-01": 5}, "reserve must not change its input")


class TaskFixtureTests(unittest.TestCase):
    """Each task's template fails exactly the expected acceptance cases; the scripted fix passes everything."""

    def check_task(self, task: str, app_file: str, test_file: str):
        task_dir = ROOT / "tasks" / task
        contract = json.loads((task_dir / "task.json").read_text())
        acceptance = task_dir / "checks/acceptance.py"
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder) / "work"
            copy_tree(task_dir / "template", work)
            result = run_python(acceptance, str(work), cwd=work)
            cases = acceptance_evidence(result.stdout, contract["acceptance_cases"])
            self.assertEqual(result.exit_code, 1)
            self.assertEqual([c["name"] for c in cases if not c["passed"]], contract["expected_initial_failures"])
            _, baseline = unit(work, "tests_baseline")
            self.assertTrue(unit_passed(baseline))
            scripted = load_scripted(task)
            (work / app_file).write_text(scripted.FIXED)
            (work / test_file).write_text(scripted.TESTS)
            result = run_python(acceptance, str(work), cwd=work)
            self.assertEqual(result.exit_code, 0, result.stdout)
            self.assertTrue(all(c["passed"] for c in acceptance_evidence(result.stdout, contract["acceptance_cases"])))
            for folder_name in ("tests_baseline", "tests_qa"):
                _, evidence = unit(work, folder_name)
                self.assertTrue(unit_passed(evidence), evidence)
            # The scripted QA tests must notice the original bug (what the mutation check enforces).
            (work / app_file).write_text((task_dir / "template" / app_file).read_text())
            _, evidence = unit(work, "tests_qa")
            self.assertTrue(unit_sensitive(evidence), evidence)

    def test_greeting_fixture(self):
        self.check_task("greeting", "app/greeting.py", "tests_qa/test_greeting.py")

    def test_discount_fixture(self):
        self.check_task("discount", "shop/pricing.py", "tests_qa/test_pricing.py")

    def test_acceptance_evidence_requires_contract_order(self):
        with self.assertRaises(ValueError):
            acceptance_evidence(json.dumps([{"name": "b", "passed": True}]), ["a", "b"])
        with self.assertRaises(ValueError):
            acceptance_evidence(json.dumps([{"name": "a", "passed": "yes"}]), ["a"])


if __name__ == "__main__":
    unittest.main()
