"""The live adapter against a fake `claude` executable: argv, stdin delivery, envelope parsing,
process handling and the whole engine loop with provider=claude. No real model is involved."""
import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

from four_roles import claude_cli
from four_roles.engine import Engine, new_run
from four_roles.roles import ClaudeCodeWorker
from tests.support import DirectVerifier, TempProject

FAKE = r'''#!/usr/bin/env python3
"""Fake claude: answers --version, auth status and --help, and plays one role from the packet."""
import importlib.util, json, re, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
mode = (here / "mode.txt").read_text().strip() if (here / "mode.txt").exists() else "ok"
args = sys.argv[1:]
if args == ["--version"]:
    print("9.9.9 (fake)"); sys.exit(0)
if args == ["auth", "status"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"})); sys.exit(0)
if args == ["--help"]:
    print(" ".join(%(flags)s)); sys.exit(0)
if mode == "exit1":
    print("Not logged in", file=sys.stderr); sys.exit(1)
if mode == "hang":
    time.sleep(30)
prompt = sys.stdin.read()
role = re.search(r"# Packet for (\w+)", prompt).group(1)
nonce = re.search(r"Nonce: (\w+)", prompt).group(1)
spec = importlib.util.spec_from_file_location("scripted", here / "scripted.py")
scripted = importlib.util.module_from_spec(spec); spec.loader.exec_module(scripted)
packet = {"attempt": 1, "nonce": nonce, "triage_required": "Triage required" in prompt, "diff_vs_template": prompt}
report = dict(scripted.BEHAVIOURS[role](packet, Path.cwd()), nonce=nonce)
(here / "calls.log").open("a").write(json.dumps({"role": role, "argv": args[:6], "cwd": str(Path.cwd())}) + "\n")
if mode == "garbage":
    print("this is not json"); sys.exit(0)
result = {"type": "result", "subtype": "success", "is_error": False, "session_id": "fake-" + nonce[:6],
          "num_turns": 3, "duration_ms": 1200, "total_cost_usd": 0.0123, "modelUsage": {"fake-model": {}},
          "permission_denials": []}
if mode == "text":
    result["result"] = "```json\n" + json.dumps(report) + "\n```"
else:
    result["structured_output"] = report
print(json.dumps(result))
'''


class FakeClaudeCase(TempProject):
    def setUp(self):
        super().setUp()
        self.bin = Path(self.temp.name) / "bin"
        self.bin.mkdir()
        self.fake = self.bin / "claude"
        self.fake.write_text(FAKE % {"flags": json.dumps(list(claude_cli.REQUIRED_FLAGS))})
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IXUSR)
        (self.bin / "scripted.py").write_text((self.root / "tasks/greeting/scripted.py").read_text()
                                              .replace("from four_roles.errors import Infrastructure\n", "")
                                              .replace("from four_roles.roles import on_first_attempt\n",
                                                       "def on_first_attempt(a, b):\n    return b\n"))

    def mode(self, value):
        (self.bin / "mode.txt").write_text(value)

    def engine(self):
        return Engine(self.root, ClaudeCodeWorker(self.root, str(self.fake)), DirectVerifier(self.root / "checks"))


class FakeClaudeTests(FakeClaudeCase):
    def test_inspect_reads_version_auth_and_flags(self):
        info = claude_cli.inspect(str(self.fake))
        self.assertTrue(info["installed"] and info["logged_in"])
        self.assertEqual(info["auth_method"], "claude.ai")
        self.assertEqual(info["missing_flags"], [])

    def test_full_loop_with_provider_claude(self):
        run_id = new_run(self.root, self.profile(), "live", "claude")
        state = self.engine().auto(run_id)
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL", state["reason"])
        self.assertAlmostEqual(state["cost_usd"], 4 * 0.0123, places=4)
        attempt = self.root / ".runs/live/attempts/02-BUILDER-1"
        argv = json.loads((attempt / "command.json").read_text())
        self.assertEqual(argv[0], str(self.fake))
        self.assertIn("--restricted", argv)
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob,Edit,Write")
        settings = json.loads((attempt / "settings.json").read_text())
        self.assertIn("--allow app/greeting.py", settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"])
        for name in ("stdout.log", "stderr.log", "result.json", "report.json", "handoff.json", "process.json"):
            self.assertTrue((attempt / name).exists(), name)
        handoff = json.loads((attempt / "handoff.json").read_text())
        self.assertEqual(handoff["runtime"]["real_model_request"], "COMPLETED")
        self.assertEqual(handoff["runtime"]["structured_output_source"], "structured_output")
        self.assertEqual(handoff["runtime"]["num_turns"], 3)
        calls = [json.loads(line) for line in (self.bin / "calls.log").read_text().splitlines()]
        self.assertEqual([c["role"] for c in calls], ["SCOUT", "BUILDER", "QA", "REVIEWER"])
        self.assertTrue(all(c["cwd"].endswith("/.runs/live/work") for c in calls))

    def test_report_in_result_text_is_accepted_and_labelled(self):
        self.mode("text")
        run_id = new_run(self.root, self.profile(), "text", "claude")
        state = self.engine().stage(run_id)
        self.assertEqual(state["next_role"], "BUILDER")
        handoff = json.loads((self.root / ".runs/text/attempts/01-SCOUT-1/handoff.json").read_text())
        self.assertEqual(handoff["runtime"]["structured_output_source"], "result_text")

    def test_cli_exit_code_timeout_and_garbage_are_retryable_infrastructure(self):
        for mode, fragment in (("exit1", "exited 1"), ("garbage", "no result message")):
            with self.subTest(mode=mode):
                self.mode(mode)
                run_id = new_run(self.root, self.profile(), f"m-{mode}", "claude")
                state = self.engine().auto(run_id)
                self.assertEqual((state["status"], state["retryable"]), ("BLOCKED", True))
                self.assertIn(fragment, state["reason"])
        self.mode("hang")
        profile = json.loads(self.profile().read_text())
        profile["limits"]["worker_timeout_seconds"] = 1
        path = self.root / "profiles/fast.json"
        path.write_text(json.dumps(profile))
        run_id = new_run(self.root, path, "m-hang", "claude")
        state = self.engine().auto(run_id)
        self.assertEqual((state["status"], state["retryable"]), ("BLOCKED", True))
        self.assertIn("timeout", state["reason"])


if __name__ == "__main__":
    unittest.main()
