"""Every demo ticket runs offline to approval, every scenario ends where its description says, and the
contracts are consistent with the seeded code. DirectVerifier runs the checks without the sandbox."""
import json
import unittest
from pathlib import Path

from four_roles.engine import ROOT, Engine, new_run
from four_roles.errors import Blocked
from four_roles.profile import load_profile
from four_roles.roles import scenario_names
from tests.support import DirectVerifier, TempProject

TICKETS = sorted(p.name for p in (ROOT / "tasks").glob("demo-*"))
EXPECTED_END = {  # scenario -> final status; everything else is expected to reach approval
    "builder-fixes-the-test": "AWAITING_HUMAN_APPROVAL",
}


class DemoProject(TempProject):
    def setUp(self):
        super().setUp()
        from four_roles.workspace import copy_tree
        copy_tree(ROOT / "demo", self.root / "demo")

    def engine(self):
        return Engine(self.root, None, DirectVerifier(self.root / "checks"))


class DemoTicketTests(DemoProject):
    def test_every_ticket_has_a_consistent_contract_and_reaches_approval(self):
        self.assertEqual(TICKETS, ["demo-01", "demo-02", "demo-03", "demo-04", "demo-05", "demo-06", "demo-07", "demo-09"])
        for ticket in TICKETS:
            with self.subTest(ticket=ticket):
                config = load_profile(self.root, self.profile("demo"), "scripted", f"tasks/{ticket}")
                self.assertEqual(config["_task_dir"], f"tasks/{ticket}")
                run_id = new_run(self.root, self.profile("demo"), ticket, "scripted", None, f"tasks/{ticket}")
                state = self.engine().auto(run_id)
                self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL", state["reason"])
                self.assertEqual(state["repair_cycles"], 0)
                self.assertEqual(state["source"]["kind"], "dir")
                checks = state["verification"]["checks"]
                self.assertTrue(checks["mutation"]["sensitive"], f"{ticket}: QA tests must notice the original bug")

    def test_every_scenario_ends_as_described(self):
        for ticket in TICKETS:
            for scenario in scenario_names(self.root / "tasks" / ticket):
                with self.subTest(ticket=ticket, scenario=scenario):
                    run_id = new_run(self.root, self.profile("demo"), f"{ticket}-{scenario}", "scripted", scenario,
                                     f"tasks/{ticket}")
                    state = self.engine().auto(run_id)
                    self.assertEqual(state["status"], EXPECTED_END.get(scenario, "AWAITING_HUMAN_APPROVAL"), state["reason"])
                    self.assertEqual(state["repair_cycles"], 1, "each scenario costs exactly one repair cycle")
                    outcomes = [e["outcome"] for e in state["history"]]
                    self.assertNotEqual(outcomes, ["PASSED"] * 4, "a scenario must show something going wrong")

    def test_ticket_04_carves_the_wrong_test_out_of_the_baseline(self):
        config = load_profile(self.root, self.profile("demo"), "scripted", "tasks/demo-04")
        self.assertEqual(config["checks"]["baseline"]["exclude"], ["test_inventory.py"])
        self.assertEqual(config["checks"]["inventory_tests"]["kind"], "command")
        self.assertIn("tests/test_inventory.py", config["roles"]["QA"]["allowed_paths"])
        self.assertNotIn("inventory_tests", config["stage_checks"]["BUILDER"])
        run_id = new_run(self.root, self.profile("demo"), "t04", "scripted", None, "tasks/demo-04")
        state = self.engine().auto(run_id)
        self.assertTrue(state["verification"]["checks"]["inventory_tests"]["passed"])
        fixed = (self.root / ".runs/t04/work/tests/test_inventory.py").read_text()
        self.assertIn("assertRaises(InsufficientStock)", fixed)

    def test_ticket_08_has_no_contract_on_purpose(self):
        self.assertTrue((self.root / "demo/tickets/08-make-the-cli-nicer.md").exists())
        with self.assertRaises(Blocked):
            load_profile(self.root, self.profile("demo"), "scripted", "tasks/demo-08")

    def test_scenarios_are_listed_for_the_demo_profile(self):
        names = scenario_names(self.root / "tasks/demo-02")
        self.assertEqual(list(names), ["bare-number"])


class DemoSuiteTests(unittest.TestCase):
    def test_demo_baseline_suite_is_green_with_every_bug_present(self):
        import subprocess
        import sys
        result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests"],
                                cwd=ROOT / "demo", capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("OK", result.stderr)

    def test_task_json_files_name_their_tickets(self):
        for ticket in TICKETS:
            task = json.loads((ROOT / "tasks" / ticket / "task.json").read_text())
            self.assertIn("demo/tickets/", task["notes_for_humans"], ticket)


if __name__ == "__main__":
    unittest.main()
