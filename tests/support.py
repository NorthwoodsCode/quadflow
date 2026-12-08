"""Shared test helpers. Nothing here talks to a model."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from four_roles.engine import ROOT
from four_roles.process import run
from four_roles.verify import Verifier, check_argv
from four_roles.workspace import copy_tree

CONTRACT_DIRS = ("tasks", "roles", "checks", "hooks", "profiles")


class DirectVerifier(Verifier):
    """Runs the same check commands without bubblewrap. Test-only: fixture code runs on the host."""

    def probe(self) -> str:
        return "direct (no sandbox; tests only)"

    def command(self, work: Path, task_dir: Path, argv: list[str], config: dict) -> list[str]:
        translated = []
        for part in argv:
            if part == "/work":
                part = str(work)
            elif part.startswith("/task_checks/"):
                part = str(task_dir / "checks" / part[len("/task_checks/"):])
            elif part.startswith("/checks/"):
                part = str(self.shared_checks / part[len("/checks/"):])
            elif part == "/checks":
                part = str(self.shared_checks)
            translated.append(part)
        translated[0] = sys.executable
        return translated


def sandbox_available() -> bool:
    try:
        Verifier(ROOT / "checks").probe()
        return True
    except Exception:
        return False


class TempProject(unittest.TestCase):
    """A disposable copy of the contract directories, so tests can create runs and mutate files."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="four-roles-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        self.root.mkdir()
        for name in CONTRACT_DIRS:
            copy_tree(ROOT / name, self.root / name)

    def profile(self, name: str = "greeting") -> Path:
        return self.root / "profiles" / f"{name}.json"


def run_python(script: Path, *args: str, cwd: Path | None = None, stdin: str = "", timeout: int = 60):
    return run([sys.executable, "-I", "-B", str(script), *args], cwd or script.parent, timeout, stdin=stdin)


__all__ = ["DirectVerifier", "TempProject", "sandbox_available", "run_python", "check_argv", "shutil"]
