"""The state machine with scripted roles. No sandbox and no model: DirectVerifier runs the same
check commands on the host, against repository-authored fixtures only."""
import json
import os
import unittest
from pathlib import Path

from four_roles.engine import Engine, lock, new_run, reset, run_path, write_json
from four_roles.errors import Blocked, Infrastructure
from four_roles.profile import ROLES, read_json
from four_roles.roles import ScriptedWorker, load_scripted
from four_roles.workspace import copy_tree, snapshot
from tests.support import DirectVerifier, TempProject

STILL_BUGGY = ('import sys\n\ndef greet(name=None):\n    return f"Hello, {name.strip() if name else \'World\'}!"\n\n'
               'if __name__ == "__main__":\n    print(greet(sys.argv[1] if len(sys.argv) > 1 else None))\n')
TAUTOLOGY = "import unittest\n\nclass T(unittest.TestCase):\n    def test_anything(self):\n        self.assertTrue(True)\n"
WRONG_TEST = ("import unittest\nfrom app.greeting import greet\n\nclass T(unittest.TestCase):\n"
              "    def test_name(self):\n        self.assertEqual(greet('Brandon'), 'Hello Brandon!')\n")


def once(first, then):
    """Behave like `first` on the first call and like `then` afterwards."""
    calls = []

    def behaviour(packet, work):
        calls.append(1)
        return (first if len(calls) == 1 else then)(packet, work)
    return behaviour


class EngineCase(TempProject):
    def setUp(self):
        super().setUp()
        self.good = dict(load_scripted(self.root / "tasks/greeting").behaviours)

    def engine(self, behaviours=None):
        worker = ScriptedWorker(dict(self.good, **(behaviours or {})))
        return Engine(self.root, worker, DirectVerifier(self.root / "checks")), worker

    def new(self, task="greeting", run_id="t", profile=None):
        return new_run(self.root, profile or self.profile(task), run_id, "scripted")

    def state(self, run_id="t"):
        return read_json(self.root / ".runs" / run_id / "state.json")

    def work(self, run_id="t"):
        return self.root / ".runs" / run_id / "work"


class HappyPathTests(EngineCase):
    def test_reaches_approval_with_every_artifact(self):
        self.new()
        engine, worker = self.engine()
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, list(ROLES))
        self.assertEqual(set(state["verification"]["checks"]), {"baseline", "acceptance", "qa", "mutation"})
        self.assertTrue(state["verification"]["checks"]["mutation"]["sensitive"])
        self.assertEqual(len(state["history"]), 4)
        for entry in state["history"]:
            attempt = (self.root / ".runs/t" / entry["handoff"]).parent
            for name in ("prompt.txt", "system_prompt.txt", "packet.json", "handoff.json", "report.json", "before"):
                self.assertTrue((attempt / name).exists(), name)
        engine.integrity(run_path(self.root, "t"), state, read_json(self.root / ".runs/t/config.json"))

    def test_approval_binds_to_the_snapshot_and_never_mutates_on_mismatch(self):
        self.new()
        engine, _ = self.engine()
        state = engine.auto("t")
        with self.assertRaisesRegex(Blocked, "nothing changed"):
            engine.approve("t", "wrong")
        self.assertEqual(self.state()["status"], "AWAITING_HUMAN_APPROVAL")
        approved = engine.approve("t", state["verified_snapshot"])
        self.assertEqual(approved["status"], "PASSED")
        self.assertTrue(approved["approval"]["scripted_demo"])
        with self.assertRaisesRegex(Blocked, "not awaiting"):
            engine.approve("t", state["verified_snapshot"])
        self.assertEqual(self.state()["status"], "PASSED")

    def test_edited_copy_cannot_be_approved(self):
        self.new()
        engine, _ = self.engine()
        state = engine.auto("t")
        (self.work() / "app/greeting.py").write_text("tampered")
        with self.assertRaisesRegex(Blocked, "outside the orchestrator"):
            engine.approve("t", state["verified_snapshot"])

    def test_discount_task_runs_from_configuration_alone(self):
        self.new(task="discount")
        behaviours = dict(load_scripted(self.root / "tasks/discount").behaviours)
        engine = Engine(self.root, ScriptedWorker(behaviours), DirectVerifier(self.root / "checks"))
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        changed = [f for e in state["history"] for f in e["changed_files"]]
        self.assertEqual(changed, ["shop/pricing.py", "tests_qa/test_pricing.py"])

    def test_packets_give_each_role_only_what_it_should_see(self):
        self.new()
        engine, _ = self.engine()
        engine.auto("t")
        packets = {p.parent.name.split("-")[1]: read_json(p)
                   for p in (self.root / ".runs/t/attempts").glob("*/packet.json")}
        self.assertIsNone(packets["SCOUT"]["verification"])
        self.assertIsNotNone(packets["BUILDER"]["scout_report"])
        self.assertIsNone(packets["BUILDER"]["diff_vs_template"])
        self.assertIsNone(packets["REVIEWER"]["scout_report"])
        self.assertEqual(packets["REVIEWER"]["disagreements"], [])
        self.assertIn("+    cleaned", packets["REVIEWER"]["diff_vs_template"])
        self.assertTrue(packets["REVIEWER"]["verification"]["passed"])
        prompt = (self.root / ".runs/t/attempts/04-REVIEWER-1/prompt.txt").read_text()
        self.assertNotIn("Strip the name before the World fallback", prompt, "Builder's summary must not leak")

    def test_stage_order_and_locks_are_enforced(self):
        self.new()
        engine, _ = self.engine()
        with self.assertRaisesRegex(Blocked, "next role is SCOUT"):
            engine.stage("t", "QA")
        with lock(self.root / ".runs/t/.lock"):
            with self.assertRaisesRegex(Blocked, "Another orchestrator"):
                engine.stage("t")

    def test_reset_requires_the_exact_id(self):
        self.new()
        for confirmation in (None, "yes", "T"):
            with self.assertRaises(Blocked):
                reset(self.root, "t", confirmation)
        reset(self.root, "t", "t")
        self.assertFalse((self.root / ".runs/t").exists())


class OwnershipTests(EngineCase):
    def test_out_of_scope_write_is_reverted_and_the_role_is_asked_again(self):
        def tamper(packet, work):
            (work / "tests_baseline/test_baseline.py").write_text("import unittest\n")
            return self.good["BUILDER"](packet, work)
        self.new()
        engine, worker = self.engine({"BUILDER": once(tamper, self.good["BUILDER"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "BUILDER", "QA", "REVIEWER"])
        self.assertEqual(state["repair_cycles"], 1)
        violation = state["history"][1]
        self.assertEqual(violation["outcome"], "SCOPE_VIOLATION")
        handoff = read_json(self.root / ".runs/t" / violation["handoff"])
        self.assertEqual(handoff["scope_violations"], ["tests_baseline/test_baseline.py"])
        self.assertIn("app/greeting.py", handoff["reverted"], "in-scope edits are reverted too")
        template = (self.root / "tasks/greeting/template/tests_baseline/test_baseline.py").read_text()
        self.assertEqual((self.work() / "tests_baseline/test_baseline.py").read_text(), template)

    def test_symlink_from_a_worker_is_fully_reverted(self):
        def escape(packet, work):
            os.symlink("/etc", work / "escape")
            return self.good["BUILDER"](packet, work)
        self.new()
        engine, _ = self.engine({"BUILDER": once(escape, self.good["BUILDER"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertFalse((self.work() / "escape").exists())
        self.assertEqual(state["history"][1]["outcome"], "SCOPE_VIOLATION")

    def test_declared_and_observed_changes_are_compared(self):
        def quiet(packet, work):
            return dict(self.good["BUILDER"](packet, work), changed_files=[])
        self.new()
        engine, _ = self.engine({"BUILDER": quiet})
        state = engine.auto("t")
        handoff = read_json(self.root / ".runs/t" / state["history"][1]["handoff"])
        self.assertTrue(handoff["notes"])
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")


class ReportTests(EngineCase):
    def test_invalid_report_keeps_in_scope_edits_and_asks_again(self):
        def malformed(packet, work):
            report = self.good["BUILDER"](packet, work)
            report.pop("evidence")
            return report

        def report_only(packet, work):
            return dict(self.good["BUILDER"](packet, work))
        self.new()
        engine, worker = self.engine({"BUILDER": once(malformed, report_only)})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(state["history"][1]["outcome"], "INVALID_REPORT")
        self.assertEqual(worker.calls.count("BUILDER"), 2)

    def test_stale_nonce_is_an_invalid_report(self):
        self.new()
        engine, _ = self.engine({"SCOUT": lambda p, w: dict(self.good["SCOUT"](p, w), nonce="stale")})
        state = engine.stage("t")
        self.assertEqual(state["history"][0]["outcome"], "INVALID_REPORT")
        self.assertEqual(state["next_role"], "SCOUT")
        self.assertEqual(state["repair_cycles"], 1)

    def test_worker_blocked_outcome_is_terminal_and_not_retryable(self):
        def blocked(packet, work):
            return {"outcome": "BLOCKED", "summary": "cannot", "findings": [], "evidence": [],
                    "repair_target": "NONE", "blocking_issues": ["no access"], "changed_files": []}
        self.new()
        engine, _ = self.engine({"SCOUT": blocked})
        state = engine.auto("t")
        self.assertEqual(state["status"], "BLOCKED")
        self.assertFalse(state["retryable"])
        with self.assertRaises(Blocked):
            engine.retry("t")


class RoutingTests(EngineCase):
    def test_failing_fixed_checks_return_to_builder_until_the_limit(self):
        def stubborn(packet, work):
            (work / "app/greeting.py").write_text(STILL_BUGGY)
            return self.good["BUILDER"](packet, work) | {"changed_files": ["app/greeting.py"]}
        self.new()
        engine, worker = self.engine({"BUILDER": lambda p, w: stubborn(p, w)})
        # scripted builder writes the fix inside good["BUILDER"]; overwrite afterwards to stay buggy
        def stubborn2(packet, work):
            report = self.good["BUILDER"](packet, work)
            (work / "app/greeting.py").write_text(STILL_BUGGY)
            return report
        engine, worker = self.engine({"BUILDER": stubborn2})
        state = engine.auto("t")
        self.assertEqual(state["status"], "FAILED")
        self.assertIn("repair limit", state["reason"])
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "BUILDER", "BUILDER"])
        failed = read_json(self.root / ".runs/t" / state["history"][1]["handoff"])["verification"]
        self.assertFalse(failed["checks"]["acceptance"]["passed"])
        builder_prompt = (self.root / ".runs/t/attempts/03-BUILDER-2/prompt.txt").read_text()
        self.assertIn("Why you are being asked again", builder_prompt)
        self.assertIn("whitespace", builder_prompt)

    def test_invocation_limit_stops_the_run(self):
        profile = json.loads(self.profile().read_text())
        profile["limits"]["max_invocations"] = 2
        path = self.root / "profiles/short.json"
        path.write_text(json.dumps(profile))
        self.new(profile=path)
        engine, worker = self.engine()
        state = engine.auto("t")
        self.assertEqual(state["status"], "FAILED")
        self.assertEqual(state["invocations"], 2)
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER"])

    def test_tautological_qa_tests_fail_the_mutation_check_and_return_to_qa(self):
        def tautology(packet, work):
            (work / "tests_qa/test_greeting.py").write_text(TAUTOLOGY)
            return self.good["QA"](packet, work) | {"summary": "trust me"}
        def tautology2(packet, work):
            report = self.good["QA"](packet, work)
            (work / "tests_qa/test_greeting.py").write_text(TAUTOLOGY)
            return report
        self.new()
        engine, worker = self.engine({"QA": once(tautology2, self.good["QA"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "QA", "REVIEWER"])
        first_qa = read_json(self.root / ".runs/t" / state["history"][2]["handoff"])
        self.assertFalse(first_qa["verification"]["checks"]["mutation"]["passed"])
        self.assertIn("against the original code", (self.root / ".runs/t/attempts/04-QA-2/prompt.txt").read_text())

    def test_wrong_qa_tests_trigger_triage_and_the_reviewer_sends_them_back(self):
        def wrong(packet, work):
            report = self.good["QA"](packet, work)
            (work / "tests_qa/test_greeting.py").write_text(WRONG_TEST)
            return report
        def triage(packet, work):
            if packet["triage_required"]:
                return {"outcome": "FAILED", "summary": "test expects 'Hello Brandon!' without the comma",
                        "findings": ["tests_qa/test_greeting.py:6 wrong literal"], "evidence": ["Read the test"],
                        "repair_target": "QA", "blocking_issues": [], "changed_files": []}
            return self.good["REVIEWER"](packet, work)
        self.new()
        engine, worker = self.engine({"QA": once(wrong, self.good["QA"]), "REVIEWER": triage})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "REVIEWER", "QA", "REVIEWER"])
        self.assertIn("Triage required", (self.root / ".runs/t/attempts/04-REVIEWER-1/prompt.txt").read_text())

    def test_reviewer_without_a_triage_target_is_asked_again_until_the_limit(self):
        def wrong(packet, work):
            report = self.good["QA"](packet, work)
            (work / "tests_qa/test_greeting.py").write_text(WRONG_TEST)
            return report
        def passes(packet, work):
            return dict(self.good["REVIEWER"](packet, work), outcome="PASSED", repair_target="NONE")
        self.new()
        engine, worker = self.engine({"QA": wrong, "REVIEWER": passes})
        state = engine.auto("t")
        self.assertEqual(state["status"], "FAILED")
        self.assertIn("triage requires repair_target", state["reason"])
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "REVIEWER", "REVIEWER", "REVIEWER"])
        for attempt in ("04-REVIEWER-1", "05-REVIEWER-2", "06-REVIEWER-3"):
            self.assertTrue(read_json(self.root / ".runs/t/attempts" / attempt / "packet.json")["triage_required"])

    def test_invalid_reviewer_report_during_triage_keeps_the_triage_question_open(self):
        def wrong(packet, work):
            report = self.good["QA"](packet, work)
            (work / "tests_qa/test_greeting.py").write_text(WRONG_TEST)
            return report
        def garbage(packet, work):
            return {"garbage": 1}
        self.new()
        engine, worker = self.engine({"QA": once(wrong, self.good["QA"]),
                                      "REVIEWER": once(garbage, self.good["REVIEWER"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "REVIEWER", "REVIEWER", "QA", "REVIEWER"])
        self.assertTrue(read_json(self.root / ".runs/t/attempts/05-REVIEWER-2/packet.json")["triage_required"])

    def test_triage_decision_with_passed_outcome_is_still_honoured(self):
        def wrong(packet, work):
            report = self.good["QA"](packet, work)
            (work / "tests_qa/test_greeting.py").write_text(WRONG_TEST)
            return report
        def decides(packet, work):
            if packet["triage_required"]:
                return dict(self.good["REVIEWER"](packet, work), outcome="PASSED", repair_target="QA")
            return self.good["REVIEWER"](packet, work)
        self.new()
        engine, worker = self.engine({"QA": once(wrong, self.good["QA"]), "REVIEWER": decides})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "REVIEWER", "QA", "REVIEWER"])

    def test_misnamed_qa_file_gets_a_naming_explanation(self):
        def misnamed(packet, work):
            (work / "tests_qa/greeting_tests.py").write_text(
                "import unittest\nfrom app.greeting import greet\n\nclass T(unittest.TestCase):\n"
                "    def test_trim(self):\n        self.assertEqual(greet(' B '), 'Hello, B!')\n")
            return {"outcome": "PASSED", "summary": "wrote the tests", "findings": [], "evidence": ["Wrote a file"],
                    "repair_target": "NONE", "blocking_issues": [], "changed_files": ["tests_qa/greeting_tests.py"]}
        self.new()
        engine, _ = self.engine({"QA": once(misnamed, self.good["QA"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        prompt = (self.root / ".runs/t/attempts/04-QA-2/prompt.txt").read_text()
        self.assertIn("test*.py", prompt)

    def test_builder_failed_report_naming_qa_does_not_leak_to_the_reviewer(self):
        def complains(packet, work):
            report = self.good["BUILDER"](packet, work)
            return dict(report, outcome="FAILED", repair_target="QA",
                        summary="SECRET-BUILDER-PROSE the baseline tests look thin")
        self.new()
        engine, worker = self.engine({"BUILDER": complains})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(state["repair_cycles"], 1)
        reviewer_prompt = (self.root / ".runs/t/attempts/04-REVIEWER-1/prompt.txt").read_text()
        self.assertNotIn("SECRET-BUILDER-PROSE", reviewer_prompt)
        self.assertIn("Earlier attempts that did not pass", reviewer_prompt)
        qa_prompt = (self.root / ".runs/t/attempts/03-QA-1/prompt.txt").read_text()
        self.assertIn("SECRET-BUILDER-PROSE", qa_prompt, "QA may read the Builder's complaint")

    def test_reviewer_rejection_reruns_builder_qa_and_review(self):
        def reject(packet, work):
            return {"outcome": "FAILED", "summary": "the fallback should also apply to None", "findings": ["x"],
                    "evidence": ["diff"], "repair_target": "BUILDER", "blocking_issues": [], "changed_files": []}
        self.new()
        engine, worker = self.engine({"REVIEWER": once(reject, self.good["REVIEWER"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "REVIEWER", "BUILDER", "QA", "REVIEWER"])
        second_review = read_json(self.root / ".runs/t/attempts/07-REVIEWER-2/packet.json")
        self.assertEqual([d["role"] for d in second_review["disagreements"]], ["REVIEWER"])
        rebuild = read_json(self.root / ".runs/t/attempts/05-BUILDER-2/packet.json")
        self.assertIn("fallback should also apply", rebuild["repair_reason"])
        self.assertIsNotNone(rebuild["diff_vs_template"])


class ScenarioTests(EngineCase):
    def test_every_greeting_scenario_runs_to_its_expected_end(self):
        from four_roles.roles import scenario_names
        expected = {"scope-violation": "AWAITING_HUMAN_APPROVAL", "half-fix": "AWAITING_HUMAN_APPROVAL",
                    "stubborn-builder": "FAILED", "weak-qa": "AWAITING_HUMAN_APPROVAL",
                    "wrong-test": "AWAITING_HUMAN_APPROVAL", "reviewer-rejects": "AWAITING_HUMAN_APPROVAL",
                    "flaky-cli": "BLOCKED"}
        names = scenario_names(self.root / "tasks/greeting")
        self.assertEqual(set(names), set(expected))
        for name, final in expected.items():
            with self.subTest(scenario=name):
                run_id = new_run(self.root, self.profile(), f"s-{name}", "scripted", name)
                engine = Engine(self.root, None, DirectVerifier(self.root / "checks"))
                state = engine.auto(run_id)
                self.assertEqual(state["status"], final, state["reason"])
                if name == "flaky-cli":
                    self.assertTrue(state["retryable"])
                    self.assertEqual(engine.retry(run_id)["status"], "IDLE")
                    self.assertEqual(engine.auto(run_id)["status"], "AWAITING_HUMAN_APPROVAL")

    def test_discount_magic_number_scenario_is_caught_only_by_the_reviewer(self):
        run_id = new_run(self.root, self.profile("discount"), "magic", "scripted", "magic-number")
        engine = Engine(self.root, None, DirectVerifier(self.root / "checks"))
        state = engine.auto(run_id)
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        outcomes = [(e["role"], e["outcome"]) for e in state["history"]]
        self.assertEqual(outcomes, [("SCOUT", "PASSED"), ("BUILDER", "PASSED"), ("QA", "PASSED"),
                                    ("REVIEWER", "FAILED"), ("BUILDER", "PASSED"), ("QA", "PASSED"),
                                    ("REVIEWER", "PASSED")])
        first_review = read_json(self.root / ".runs/magic" / state["history"][3]["handoff"])
        self.assertTrue(first_review["verification"]["passed"], "every check passed; only review caught it")

    def test_unknown_scenario_and_scenario_without_scripted_are_rejected(self):
        with self.assertRaisesRegex(Blocked, "Unknown scenario"):
            new_run(self.root, self.profile(), "x", "scripted", "nope")
        with self.assertRaisesRegex(Blocked, "scripted"):
            new_run(self.root, self.profile(), "y", None, "weak-qa")


class RecoveryTests(EngineCase):
    def test_check_infrastructure_failure_keeps_edits_and_retry_reruns_only_the_checks(self):
        class FlakyVerifier(DirectVerifier):
            failures = 1

            def run_checks(self, work, task_dir, config, task, names, log_dir):
                # Flake once, on the Builder stage's checks (not on the initial template validation).
                if FlakyVerifier.failures and "attempts" in str(log_dir):
                    FlakyVerifier.failures -= 1
                    raise Infrastructure("bwrap flake")
                return super().run_checks(work, task_dir, config, task, names, log_dir)
        self.new()
        worker = ScriptedWorker(dict(self.good))
        engine = Engine(self.root, worker, FlakyVerifier(self.root / "checks"))
        state = engine.auto("t")
        self.assertEqual((state["status"], state["retryable"]), ("BLOCKED", True))
        self.assertEqual(state["roles"]["BUILDER"], "CHECKS_PENDING")
        self.assertIn("cleaned", (self.work() / "app/greeting.py").read_text(), "the Builder's edit is kept")
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER"])
        self.assertEqual(len(state["history"]), 1, "no handoff is final until the checks ran")
        state = engine.retry("t")
        self.assertEqual((state["status"], state["next_role"]), ("IDLE", "QA"))
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER"], "retry did not call the model again")
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(state["invocations"], 4)
        self.assertEqual([e["outcome"] for e in state["history"]], ["PASSED"] * 4)

    def test_unexpected_exception_fails_closed_and_is_retryable(self):
        def broken(packet, work):
            (work / "app/greeting.py").write_text("partial")
            raise RuntimeError("tool defect")
        self.new()
        engine, _ = self.engine({"BUILDER": once(broken, self.good["BUILDER"])})
        state = engine.auto("t")
        self.assertEqual((state["status"], state["retryable"]), ("BLOCKED", True))
        self.assertIn("RuntimeError", state["reason"])
        template = (self.root / "tasks/greeting/template/app/greeting.py").read_text()
        self.assertEqual((self.work() / "app/greeting.py").read_text(), template)
        self.assertTrue((self.root / ".runs/t/attempts/02-BUILDER-1/error.txt").exists())
        engine.retry("t")
        self.assertEqual(engine.auto("t")["status"], "AWAITING_HUMAN_APPROVAL")

    def test_unexpected_error_during_checks_reverts_and_stays_retryable(self):
        class BrokenVerifier(DirectVerifier):
            failures = 1

            def mutation_check(self, *args, **kwargs):
                if BrokenVerifier.failures:
                    BrokenVerifier.failures -= 1
                    raise OSError("disk full (simulated)")
                return super().mutation_check(*args, **kwargs)
        self.new()
        worker = ScriptedWorker(dict(self.good))
        engine = Engine(self.root, worker, BrokenVerifier(self.root / "checks"))
        state = engine.auto("t")
        self.assertEqual((state["status"], state["retryable"]), ("BLOCKED", True))
        self.assertIn("OSError", state["reason"])
        self.assertFalse((self.work() / "tests_qa/test_greeting.py").exists(), "the QA attempt was reverted")
        engine.retry("t")
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL", state["reason"])
        self.assertEqual(worker.calls, ["SCOUT", "BUILDER", "QA", "QA", "REVIEWER"])

    def test_infrastructure_failure_reverts_and_is_retryable(self):
        def flaky(packet, work):
            (work / "app/greeting.py").write_text("half written")
            raise Infrastructure("rate limited")
        self.new()
        engine, worker = self.engine({"BUILDER": once(flaky, self.good["BUILDER"])})
        state = engine.auto("t")
        self.assertEqual(state["status"], "BLOCKED")
        self.assertTrue(state["retryable"])
        template = (self.root / "tasks/greeting/template/app/greeting.py").read_text()
        self.assertEqual((self.work() / "app/greeting.py").read_text(), template)
        self.assertEqual(state["history"][-1]["outcome"], "INFRASTRUCTURE")
        state = engine.retry("t")
        self.assertEqual((state["status"], state["next_role"]), ("IDLE", "BUILDER"))
        state = engine.auto("t")
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        self.assertEqual(state["repair_cycles"], 0, "infrastructure retries are not repair cycles")

    def test_interrupted_orchestrator_is_recovered_by_retry(self):
        self.new()
        engine, _ = self.engine()
        engine.stage("t")
        folder = run_path(self.root, "t")
        attempt = folder / "attempts/02-BUILDER-1"
        attempt.mkdir(parents=True)
        copy_tree(folder / "work", attempt / "before")
        (folder / "work/app/greeting.py").write_text("partial")
        state = self.state()
        state.update(status="RUNNING", active_role="BUILDER", latest_attempt="attempts/02-BUILDER-1",
                     invocations=2)
        state["attempts"]["BUILDER"] = 1
        write_json(folder / "state.json", state)
        with self.assertRaisesRegex(Blocked, "RUNNING"):
            engine.stage("t")
        state = engine.retry("t")
        self.assertEqual((state["status"], state["next_role"]), ("IDLE", "BUILDER"))
        self.assertEqual(snapshot(folder / "work"), snapshot(attempt / "before"))
        self.assertEqual(engine.auto("t")["status"], "AWAITING_HUMAN_APPROVAL")

    def test_contract_change_blocks_without_retry(self):
        self.new()
        engine, _ = self.engine()
        (self.root / "roles/SCOUT.md").write_text("# SCOUT\nchanged\n")
        state = engine.stage("t")
        self.assertEqual(state["status"], "BLOCKED")
        self.assertFalse(state["retryable"])
        self.assertIn("Contract files changed", state["reason"])

    def test_external_edit_of_the_working_copy_blocks(self):
        self.new()
        engine, _ = self.engine()
        (self.work() / "app/greeting.py").write_text("edited by hand")
        state = engine.stage("t")
        self.assertEqual(state["status"], "BLOCKED")
        self.assertIn("outside the orchestrator", state["reason"])

    def test_unrelated_files_and_caches_never_affect_a_run(self):
        self.new()
        (self.root / "README.md").write_text("notes")
        (self.root / "profiles/greeting.json").write_text("{}")  # profiles are frozen into the run
        (self.work() / "app/__pycache__").mkdir()
        (self.work() / "app/__pycache__/greeting.cpython-312.pyc").write_bytes(b"x")
        engine, _ = self.engine()
        self.assertEqual(engine.auto("t")["status"], "AWAITING_HUMAN_APPROVAL")


if __name__ == "__main__":
    unittest.main()
