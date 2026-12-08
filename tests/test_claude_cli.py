"""The adapter's command line, envelope parsing and report validation. No model is called."""
import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from four_roles import claude_cli
from four_roles.errors import Infrastructure, InvalidReport

WRITER = {"tools": ["Read", "Grep", "Glob", "Edit", "Write"], "allowed_paths": ["app/greeting.py"],
          "model": None, "effort": None}
READER = {"tools": ["Read", "Grep", "Glob"], "allowed_paths": [], "model": "sonnet", "effort": "low"}


def report(nonce="n"):
    return {"nonce": nonce, "outcome": "PASSED", "summary": "ok", "findings": [], "evidence": ["x"],
            "repair_target": "NONE", "blocking_issues": [], "changed_files": []}


class CommandLineTests(unittest.TestCase):
    def test_writer_role_gets_scoped_write_tools_and_accept_edits(self):
        argv = claude_cli.build_argv("claude", WRITER, Path("/tmp/settings.json"), "SYSTEM")
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob,Edit,Write")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "acceptEdits")
        allowed = argv[argv.index("--allowedTools") + 1:argv.index("--allowedTools") + 6]
        self.assertEqual(allowed, ["Read", "Grep", "Glob", "Edit", "Write"])
        for flag in ("--print", "--restricted", "--strict-mcp-config", "--no-session-persistence",
                     "--permission-prompts", "--json-schema", "--settings", "--append-system-prompt"):
            self.assertIn(flag, argv)
        self.assertNotIn("--model", argv)
        self.assertNotIn("bypassPermissions", argv)
        self.assertNotIn("--bare", argv)
        self.assertNotIn("--safe-mode", argv, "safe mode would disable the ownership hook")
        self.assertIn("Bash", argv[argv.index("--disallowedTools") + 1:])

    def test_reader_role_cannot_write_and_passes_model_and_effort(self):
        argv = claude_cli.build_argv("claude", READER, Path("/tmp/settings.json"), "SYSTEM")
        self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob")
        self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
        self.assertEqual(argv[argv.index("--allowedTools") + 1:argv.index("--allowedTools") + 4], ["Read", "Grep", "Glob"])
        self.assertNotIn("Edit", argv[argv.index("--allowedTools"):])
        self.assertEqual(argv[argv.index("--model") + 1], "sonnet")
        self.assertEqual(argv[argv.index("--effort") + 1], "low")

    def test_schema_is_passed_inline_and_matches_validator(self):
        argv = claude_cli.build_argv("claude", READER, Path("/s.json"), "S")
        schema = json.loads(argv[argv.index("--json-schema") + 1])
        self.assertEqual(set(schema["required"]), set(claude_cli.REPORT_SCHEMA["properties"]))
        self.assertFalse(schema["additionalProperties"])

    def test_settings_carry_the_ownership_hook_with_patterns(self):
        settings = claude_cli.build_settings(Path("/repo/hooks/ownership_hook.py"), Path("/runs/x/work"),
                                             ["app/greeting.py", "tests qa/*"], Path("/runs/x/hook.log"))
        hook = settings["hooks"]["PreToolUse"][0]
        self.assertIn("Edit", hook["matcher"])
        command = hook["hooks"][0]["command"]
        self.assertIn("ownership_hook.py --work /runs/x/work", command)
        self.assertIn("--allow app/greeting.py", command)
        self.assertIn("--allow 'tests qa/*'", command)
        self.assertTrue(command.startswith(__import__("shlex").quote(__import__("sys").executable)))

    def test_environment_strips_api_keys_and_nesting_marker(self):
        with patch.dict(os.environ, {"ANTHROPIC_API_KEY": "k", "CLAUDECODE": "1", "HOME": "/h", "PATH": "/p",
                                     "CLAUDE_CODE_OAUTH_TOKEN": "t"}, clear=True):
            env = claude_cli.environment()
        self.assertEqual(env, {"HOME": "/h", "PATH": "/p"})

    def test_required_flags_cover_everything_the_argv_uses(self):
        argv = claude_cli.build_argv("claude", WRITER, Path("/s.json"), "S")
        argv += claude_cli.build_argv("claude", READER, Path("/s.json"), "S")
        used = {a for a in argv if a.startswith("--")}
        self.assertTrue(used <= set(claude_cli.REQUIRED_FLAGS), used - set(claude_cli.REQUIRED_FLAGS))


class EnvelopeTests(unittest.TestCase):
    def test_single_object_array_and_jsonl_are_accepted(self):
        result = {"type": "result", "subtype": "success", "is_error": False, "session_id": "s",
                  "structured_output": report(), "total_cost_usd": 0.01}
        for text in (json.dumps(result), json.dumps([{"type": "system"}, result]),
                     json.dumps({"type": "assistant"}) + "\n" + json.dumps(result) + "\n"):
            with self.subTest(text=text[:20]):
                parsed, meta = claude_cli.extract_report(claude_cli.parse_envelope(text))
                self.assertEqual(parsed["nonce"], "n")
                self.assertEqual(meta["structured_output_source"], "structured_output")
                self.assertEqual(meta["total_cost_usd"], 0.01)

    def test_result_text_fallback_and_fence_stripping(self):
        result = {"type": "result", "subtype": "success", "result": "```json\n" + json.dumps(report()) + "\n```"}
        parsed, meta = claude_cli.extract_report(result)
        self.assertEqual(meta["structured_output_source"], "result_text")
        self.assertEqual(parsed["outcome"], "PASSED")

    def test_errors_and_missing_results_are_infrastructure(self):
        for text in ("", "not json at all", json.dumps({"type": "system"}), "[]"):
            with self.subTest(text=text), self.assertRaises(Infrastructure):
                claude_cli.parse_envelope(text)
        for result in ({"type": "result", "subtype": "error_max_turns", "is_error": True},
                       {"type": "result", "subtype": "error_during_execution"}):
            with self.subTest(result=result), self.assertRaises(Infrastructure):
                claude_cli.extract_report(result)

    def test_finished_without_report_is_invalid_not_infrastructure(self):
        with self.assertRaises(InvalidReport):
            claude_cli.extract_report({"type": "result", "subtype": "success", "result": "I could not decide."})


class RecordedLiveEnvelopeTests(unittest.TestCase):
    """tests/fixtures/live_scout_result.json is the envelope Claude Code 2.1.302 produced for the first live
    Scout call on 2026-11-09 (--output-format json with --json-schema). It pins the shape the parser relies on."""

    def test_recorded_live_envelope_parses_through_the_structured_output_path(self):
        text = (Path(__file__).parent / "fixtures/live_scout_result.json").read_text()
        result = claude_cli.parse_envelope(text)
        report, meta = claude_cli.extract_report(result)
        self.assertEqual(meta["structured_output_source"], "structured_output")
        self.assertEqual(report["outcome"], "PASSED")
        self.assertEqual(report["changed_files"], [])
        self.assertEqual(meta["permission_denials"], [])
        self.assertGreater(meta["num_turns"], 1, "the Scout used its read tools")
        self.assertEqual(meta["models"], ["claude-fable-5-1"])
        self.assertIsInstance(meta["total_cost_usd"], float)
        claude_cli.validate_report(report, report["nonce"])


class ReportValidationTests(unittest.TestCase):
    def test_valid_report_round_trips(self):
        self.assertEqual(claude_cli.validate_report(report(), "n")["nonce"], "n")

    def test_invalid_reports(self):
        bad = [dict(report(), nonce="other"), {k: v for k, v in report().items() if k != "evidence"},
               dict(report(), extra=1), dict(report(), outcome="PASS"), dict(report(), findings="text"),
               dict(report(), summary="   "), dict(report(), outcome="BLOCKED"),
               dict(report(), blocking_issues=["x"]), dict(report(), repair_target="SCOUT")]
        for item in bad:
            with self.subTest(item=item), self.assertRaises(InvalidReport):
                claude_cli.validate_report(item, "n")

    def test_subscription_detection(self):
        self.assertTrue(claude_cli.subscription_auth("claude.ai"))
        self.assertTrue(claude_cli.subscription_auth("oauth_token"))
        self.assertFalse(claude_cli.subscription_auth("api_key"))
        self.assertFalse(claude_cli.subscription_auth(None))


if __name__ == "__main__":
    unittest.main()
