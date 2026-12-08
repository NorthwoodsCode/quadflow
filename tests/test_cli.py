"""Command-line smoke test through the real sandbox, in a disposable copy of the whole project."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from four_roles.engine import ROOT
from tests.support import sandbox_available


@unittest.skipUnless(sandbox_available(), "bubblewrap sandbox unavailable")
class CommandLineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="four-roles-cli-")
        cls.root = Path(cls.temp.name) / "project"
        shutil.copytree(ROOT, cls.root, ignore=shutil.ignore_patterns(".runs", ".git", "__pycache__", "*.pyc"))

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def cli(self, *args, expect=0):
        result = subprocess.run([sys.executable, "-B", "-m", "four_roles", *args], cwd=self.root,
                                capture_output=True, text=True, timeout=300)
        self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return result.stdout

    def test_offline_demo_end_to_end(self):
        self.assertIn("Readiness: PASSED", self.cli("doctor", "--scripted", "--strict"))
        self.assertEqual(self.cli("new", "--scripted", "--id", "cli").strip(), "cli")
        self.cli("stage", "cli", "QA", expect=2)
        out = self.cli("auto", "cli")
        self.assertIn("AWAITING_HUMAN_APPROVAL", out)
        state = json.loads(self.cli("status", "cli", "--json"))
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL")
        shown = self.cli("show", "cli")
        self.assertIn("Verified snapshot", shown)
        self.assertIn("QA tests fail on the original template: True", shown)
        self.cli("approve", "cli", "--snapshot", "bad", expect=2)
        self.assertIn("PASSED", self.cli("approve", "cli", "--snapshot", state["verified_snapshot"]))
        self.cli("retry", "cli", expect=2)
        self.cli("reset", "cli", expect=2)
        self.assertIn("deleted", self.cli("reset", "cli", "--confirm", "cli"))
        self.assertFalse((self.root / ".runs/cli").exists())


if __name__ == "__main__":
    unittest.main()
