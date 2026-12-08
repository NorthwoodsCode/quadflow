"""Task sources other than a template: a directory copy and a git export, plus the patch command."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

from four_roles.engine import Engine, export_git, new_run
from four_roles.errors import Blocked
from four_roles.workspace import copy_tree, git_style_diff
from tests.support import DirectVerifier, TempProject

GIT = shutil.which("git")


def git(repo, *args):
    return subprocess.run([GIT, "-C", str(repo), *args], capture_output=True, text=True, check=True,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(repo), "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x",
                             "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@x"})


@unittest.skipUnless(GIT, "git not installed")
class GitSourceTests(TempProject):
    def setUp(self):
        super().setUp()
        from four_roles.engine import ROOT
        copy_tree(ROOT / "demo", self.root / "demo")
        self.repo = self.root / "vendor"
        self.repo.mkdir()
        git(self.repo, "init", "-q")
        copy_tree(self.root / "demo", self.repo / "shopproject")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "seed")
        self.commit = git(self.repo, "rev-parse", "HEAD").stdout.strip()
        task = json.loads((self.root / "tasks/demo-01/task.json").read_text())
        task["source"] = {"kind": "git", "path": "vendor", "ref": "HEAD", "subdir": "shopproject"}
        (self.root / "tasks/demo-01/task.json").write_text(json.dumps(task))

    def test_export_of_a_subdirectory_at_a_commit(self):
        destination = self.root / "exported"
        commit = export_git(self.repo, "HEAD", "shopproject", destination)
        self.assertEqual(commit, self.commit)
        self.assertTrue((destination / "shop/customers.py").exists())
        self.assertFalse((destination / ".git").exists())
        with self.assertRaises(Blocked):
            export_git(self.repo, "no-such-ref", None, self.root / "nope")

    def test_symlinks_in_the_source_are_refused_at_creation_and_leave_nothing_behind(self):
        import os
        os.symlink("shop/customers.py", self.repo / "shopproject/alias.py")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-q", "-m", "link")
        with self.assertRaisesRegex(Blocked, "symlink"):
            new_run(self.root, self.profile("demo"), "linked", "scripted", None, "tasks/demo-01")
        self.assertFalse((self.root / ".runs/linked").exists(), "a failed creation leaves no run directory")

    def test_run_from_a_git_source_records_the_commit_and_ignores_later_edits(self):
        (self.repo / "shopproject/shop/customers.py").write_text("tampered after the commit\n")
        run_id = new_run(self.root, self.profile("demo"), "g", "scripted", None, "tasks/demo-01")
        state = json.loads((self.root / ".runs/g/state.json").read_text())
        self.assertEqual(state["source"], {"kind": "git", "path": "vendor", "ref": "HEAD", "subdir": "shopproject",
                                           "commit": self.commit})
        self.assertNotIn("tampered", (self.root / ".runs/g/original/shop/customers.py").read_text())
        engine = Engine(self.root, None, DirectVerifier(self.root / "checks"))
        state = engine.auto(run_id)
        self.assertEqual(state["status"], "AWAITING_HUMAN_APPROVAL", state["reason"])
        patch = engine.patch(run_id)
        self.assertEqual(patch.name, "candidate.patch")
        text = patch.read_text()
        self.assertIn("diff --git a/shop/customers.py b/shop/customers.py", text)
        self.assertIn("new file mode 100644", text)
        self.assertIn("+++ b/tests/qa/test_customer_names.py", text)
        # The patch applies to the committed tree.
        git(self.repo, "checkout", "-q", "--", "shopproject/shop/customers.py")
        git(self.repo, "apply", "--directory=shopproject", "--check", str(patch))
        git(self.repo, "apply", "--directory=shopproject", str(patch))
        self.assertIn("cleaned", (self.repo / "shopproject/shop/customers.py").read_text())
        self.assertTrue((self.repo / "shopproject/tests/qa/test_customer_names.py").exists())


@unittest.skipUnless(GIT, "git not installed")
class PatchEdgeCaseTests(unittest.TestCase):
    def test_patches_apply_for_awkward_files(self):
        import os
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            original, work, repo = Path(tmp) / "original", Path(tmp) / "work", Path(tmp) / "repo"
            original.mkdir()
            (original / "no_newline.txt").write_text("alpha")
            (original / "crlf.txt").write_bytes(b"one\r\ntwo\r\n")
            (original / "latin.txt").write_bytes(b"caf\xe9\n")
            (original / "script.sh").write_text("#!/bin/sh\necho hi\n")
            (original / "blob.bin").write_bytes(bytes(range(256)))
            (original / "gone.txt").write_text("to be deleted\n")
            copy_tree(original, work)
            (work / "no_newline.txt").write_text("alpha beta")
            (work / "crlf.txt").write_bytes(b"one\r\nthree\r\n")
            (work / "latin.txt").write_bytes(b"th\xe9\n")
            (work / "script.sh").chmod(0o755)
            (work / "blob.bin").write_bytes(bytes(range(255, -1, -1)))
            (work / "gone.txt").unlink()
            (work / "added.py").write_text("print('new')\n")
            patch = Path(tmp) / "p.patch"
            patch.write_bytes(git_style_diff(original, work).encode("utf-8", errors="surrogateescape"))
            copy_tree(original, repo)
            git(repo, "init", "-q")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "original")
            git(repo, "apply", "--check", str(patch))
            git(repo, "apply", str(patch))
            self.assertEqual((repo / "no_newline.txt").read_text(), "alpha beta")
            self.assertEqual((repo / "crlf.txt").read_bytes(), b"one\r\nthree\r\n")
            self.assertEqual((repo / "latin.txt").read_bytes(), b"th\xe9\n")
            self.assertTrue(os.access(repo / "script.sh", os.X_OK))
            self.assertEqual((repo / "blob.bin").read_bytes(), bytes(range(255, -1, -1)))
            self.assertFalse((repo / "gone.txt").exists())
            self.assertTrue((repo / "added.py").exists())


class DirSourceAndPatchTests(TempProject):
    def setUp(self):
        super().setUp()
        from four_roles.engine import ROOT
        copy_tree(ROOT / "demo", self.root / "demo")

    def test_patch_is_refused_before_verification_and_named_after_approval(self):
        run_id = new_run(self.root, self.profile("demo"), "p", "scripted", None, "tasks/demo-03")
        engine = Engine(self.root, None, DirectVerifier(self.root / "checks"))
        with self.assertRaisesRegex(Blocked, "patch is written only"):
            engine.patch(run_id)
        state = engine.auto(run_id)
        self.assertEqual(engine.patch(run_id).name, "candidate.patch")
        engine.approve(run_id, state["verified_snapshot"])
        approved = engine.patch(run_id)
        self.assertEqual(approved.name, "approved.patch")
        self.assertEqual(approved.read_text(), git_style_diff(self.root / ".runs/p/original", self.root / ".runs/p/work"))

    def test_missing_source_directory_is_rejected(self):
        task = json.loads((self.root / "tasks/demo-01/task.json").read_text())
        task["source"] = {"kind": "dir", "path": "nowhere"}
        (self.root / "tasks/demo-01/task.json").write_text(json.dumps(task))
        with self.assertRaisesRegex(Blocked, "not a directory"):
            new_run(self.root, self.profile("demo"), "x", "scripted", None, "tasks/demo-01")


if __name__ == "__main__":
    unittest.main()
