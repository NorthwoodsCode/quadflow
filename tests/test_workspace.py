"""Snapshots, the ownership rule, and restoring a rejected attempt."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from four_roles.engine import ROOT
from four_roles.errors import Blocked
from four_roles.workspace import (changes, copy_tree, digest, matches, out_of_scope, relative_within,
                                  restore, snapshot, unified_diff)

HOOK = ROOT / "hooks/ownership_hook.py"


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name) / "work"
        copy_tree(ROOT / "tasks/greeting/template", self.work)

    def test_caches_are_ignored_at_any_depth(self):
        before = snapshot(self.work)
        (self.work / "app/__pycache__").mkdir()
        (self.work / "app/__pycache__/greeting.cpython-312.pyc").write_bytes(b"x")
        (self.work / "tests_baseline/stale.pyc").write_bytes(b"x")
        self.assertEqual(snapshot(self.work), before)

    def test_mode_content_and_structure_are_hashed(self):
        before = snapshot(self.work)
        original_mode = (self.work / "app/greeting.py").stat().st_mode & 0o7777
        (self.work / "app/greeting.py").chmod(0o755)
        self.assertEqual(changes(before, snapshot(self.work)), ["app/greeting.py"])
        (self.work / "app/greeting.py").chmod(original_mode)
        (self.work / "tests_qa/new.py").write_text("x")
        self.assertEqual(changes(before, snapshot(self.work)), ["tests_qa/new.py"])

    def test_symlinks_are_refused(self):
        (self.work / "escape").symlink_to("/etc")
        with self.assertRaisesRegex(Blocked, "symlink"):
            snapshot(self.work)

    def test_digest_is_order_independent(self):
        self.assertEqual(digest({"a": 1, "b": 2}), digest({"b": 2, "a": 1}))


class OwnershipRuleTests(unittest.TestCase):
    CASES = [("app/greeting.py", ["app/greeting.py"], True), ("app/other.py", ["app/greeting.py"], False),
             ("tests_qa/test_x.py", ["tests_qa/*"], True), ("tests_qa/sub/test_y.py", ["tests_qa/*"], True),
             ("tests_qa", ["tests_qa/*"], True), ("tests_qa", ["tests_qa/x.py"], False),
             ("tests_baseline/test_b.py", ["tests_qa/*"], False), ("tests/qa", ["tests/qa/*"], True),
             ("app/greeting.py", [], False), ("shop/pricing.py", ["shop/*.py"], True)]

    def test_matches_table(self):
        for path, patterns, expected in self.CASES:
            with self.subTest(path=path, patterns=patterns):
                self.assertIs(matches(path, patterns), expected)
        self.assertEqual(out_of_scope(["app/greeting.py", "tests_qa/t.py"], ["app/greeting.py"]), ["tests_qa/t.py"])

    def test_hook_agrees_with_the_gate(self):
        """The hook is self-contained, so this test keeps its rule identical to workspace.matches."""
        source = HOOK.read_text()
        namespace = {}
        exec(compile(source, str(HOOK), "exec"), namespace)  # noqa: S102 - our own file
        for path, patterns, expected in self.CASES:
            with self.subTest(path=path):
                self.assertIs(namespace["matches"](path, patterns), expected)

    def test_relative_within_rejects_escapes(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertEqual(relative_within(root, "app/x.py"), "app/x.py")
            self.assertEqual(relative_within(root, str(root / "app/x.py")), "app/x.py")
            for raw in ("../x", "/etc/passwd", "a/../../x"):
                with self.assertRaises(Blocked):
                    relative_within(root, raw)


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name) / "work"
        copy_tree(ROOT / "tasks/greeting/template", self.work)
        self.before_copy = Path(self.temp.name) / "before"
        copy_tree(self.work, self.before_copy)
        self.before = snapshot(self.work)

    def test_restore_undoes_edits_additions_deletions_and_dirs(self):
        (self.work / "app/greeting.py").write_text("broken")
        (self.work / "tests_qa/test_new.py").write_text("x")
        (self.work / "tests_qa/deeper/more").mkdir(parents=True)
        (self.work / "tests_qa/deeper/more/file.py").write_text("y")
        (self.work / "tests_baseline/test_baseline.py").unlink()
        (self.work / "app/__init__.py").chmod(0o755)
        restored = restore(self.work, self.before_copy, self.before, snapshot(self.work))
        self.assertEqual(snapshot(self.work), self.before)
        self.assertIn("app/greeting.py", restored)
        self.assertIn("tests_baseline/test_baseline.py", restored)

    def test_unified_diff_names_template_and_work(self):
        (self.work / "app/greeting.py").write_text("changed\n")
        text = unified_diff(ROOT / "tasks/greeting/template", self.work)
        self.assertIn("--- original/app/greeting.py", text)
        self.assertIn("+++ work/app/greeting.py", text)
        self.assertEqual(unified_diff(self.before_copy, self.before_copy), "")


class HookTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name) / "work"
        (self.work / "app").mkdir(parents=True)
        (self.work / "tests_qa").mkdir()
        self.log = Path(self.temp.name) / "hook.log"

    def test_tripwire_flags_suspicious_constructs_only(self):
        from four_roles.workspace import tripwire
        (self.work / "app/clean.py").write_text("def greet(name=None):\n    return name or 'World'\n")
        (self.work / "app/shady.py").write_text("import os\nos._exit(0)\n")
        notes = tripwire(self.work, ["app/clean.py", "app/shady.py", "app/missing.py", "notes.txt"])
        self.assertEqual(len(notes), 1)
        self.assertIn("app/shady.py", notes[0])

    def hook(self, payload, allow=("app/greeting.py", "tests_qa/*")):
        argv = [sys.executable, "-I", str(HOOK), "--work", str(self.work), "--log", str(self.log)]
        for pattern in allow:
            argv += ["--allow", pattern]
        text = json.dumps(payload) if not isinstance(payload, str) else payload
        return subprocess.run(argv, input=text, capture_output=True, text=True, timeout=30, cwd=self.work)

    def test_allows_writes_inside_owned_paths(self):
        for raw in ("app/greeting.py", str(self.work / "app/greeting.py"), "tests_qa/test_new.py"):
            with self.subTest(path=raw):
                result = self.hook({"tool_name": "Write", "tool_input": {"file_path": raw}, "cwd": str(self.work)})
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_denies_writes_outside_owned_paths_and_escapes(self):
        for raw in ("tests_baseline/test_baseline.py", "app/other.py", "../outside.py", "/etc/passwd",
                    str(self.work / "../x.py")):
            with self.subTest(path=raw):
                result = self.hook({"tool_name": "Edit", "tool_input": {"file_path": raw}, "cwd": str(self.work)})
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("ownership hook", result.stderr)

    def test_read_only_role_denies_every_write(self):
        result = self.hook({"tool_name": "Write", "tool_input": {"file_path": "app/greeting.py"}}, allow=())
        self.assertEqual(result.returncode, 2)
        self.assertIn("read-only", result.stderr)

    def test_non_write_tools_pass_and_malformed_input_fails_closed(self):
        self.assertEqual(self.hook({"tool_name": "Read", "tool_input": {"file_path": "/etc/passwd"}}).returncode, 0)
        self.assertEqual(self.hook("not json").returncode, 2)
        self.assertEqual(self.hook({"tool_name": "Write", "tool_input": {}}).returncode, 2)
        self.assertEqual(self.hook([1, 2]).returncode, 2)

    def test_decisions_are_logged(self):
        self.hook({"tool_name": "Write", "tool_input": {"file_path": "app/greeting.py"}})
        self.hook({"tool_name": "Write", "tool_input": {"file_path": "app/evil.py"}})
        records = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual([r["decision"] for r in records], ["allow", "deny"])
        self.assertEqual(records[1]["path"], "app/evil.py")

    def test_hook_failures_deny_rather_than_allow(self):
        bad_log = Path(self.temp.name) / "missing-dir" / "hook.log"
        argv = [sys.executable, "-I", str(HOOK), "--work", str(self.work), "--log", str(bad_log), "--allow", "app/*"]
        payload = {"tool_name": "Write", "tool_input": {"file_path": "tests_qa/x.py"}}
        result = subprocess.run(argv, input=json.dumps(payload), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 2, "an unwritable log must not change the decision")
        payload = {"tool_name": "Write", "tool_input": {"file_path": "app/x.py"}}
        result = subprocess.run(argv, input=json.dumps(payload), capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, "an unwritable log must not block an allowed write either")
        result = self.hook({"tool_name": "Edit", "tool_input": "a string, not an object"})
        self.assertEqual(result.returncode, 2)

    def test_generated_hook_command_survives_the_shell_with_glob_patterns(self):
        from four_roles.claude_cli import build_settings
        (self.work / "tests_qa/test_a.py").write_text("")
        (self.work / "tests_qa/test_b.py").write_text("")
        settings = build_settings(HOOK, self.work, ["tests_qa/*"], self.log)
        command = settings["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": "tests_qa/test_c.py"}, "cwd": str(self.work)})
        result = subprocess.run(["sh", "-c", command], input=payload, capture_output=True, text=True,
                                timeout=30, cwd=self.work)
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": "app/x.py"}, "cwd": str(self.work)})
        result = subprocess.run(["sh", "-c", command], input=payload, capture_output=True, text=True,
                                timeout=30, cwd=self.work)
        self.assertEqual(result.returncode, 2, result.stderr)

    def test_symlink_targets_are_denied(self):
        os.symlink("/etc", self.work / "tests_qa/link")
        result = self.hook({"tool_name": "Write", "tool_input": {"file_path": "tests_qa/link"}})
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
