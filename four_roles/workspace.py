"""Working-copy snapshots, the file-ownership gate, and restoring a rejected attempt.

A snapshot maps each relative path to "dir" or "file:<mode>:<sha256>". Caches are ignored at
any depth, so forgetting `python3 -B` cannot invalidate a run. Symlinks and special files are
refused: a worker must not be able to point a path outside the copy.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import stat
from pathlib import Path

from .errors import Blocked

IGNORED_DIRS = {"__pycache__", ".git", ".pytest_cache", ".mypy_cache", ".ruff_cache"}
IGNORED_SUFFIXES = (".pyc", ".pyo")
MAX_FILE_BYTES = 8_000_000


def snapshot(root: Path | str) -> dict[str, str]:
    root = Path(root)
    if root.is_symlink() or not root.is_dir():
        raise Blocked(f"Not a real directory: {root}")
    result: dict[str, str] = {}

    def walk(folder: Path) -> None:
        for entry in sorted(folder.iterdir()):
            name = entry.relative_to(root).as_posix()
            info = entry.lstat()
            if stat.S_ISLNK(info.st_mode):
                raise Blocked(f"Unexpected symlink in working copy: {name}")
            if stat.S_ISDIR(info.st_mode):
                if entry.name in IGNORED_DIRS:
                    continue
                result[name] = "dir"
                walk(entry)
            elif stat.S_ISREG(info.st_mode):
                if entry.name.endswith(IGNORED_SUFFIXES):
                    continue
                if info.st_size > MAX_FILE_BYTES:
                    raise Blocked(f"File too large for this tool: {name}")
                digest_ = hashlib.sha256(entry.read_bytes()).hexdigest()
                result[name] = f"file:{stat.S_IMODE(info.st_mode):o}:{digest_}"
            else:
                raise Blocked(f"Unexpected special file in working copy: {name}")

    walk(root)
    return result


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def changes(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Paths added, removed or modified, sorted."""
    return sorted(path for path in before.keys() | after.keys() if before.get(path) != after.get(path))


def matches(path: str, patterns: list[str]) -> bool:
    """fnmatch-style ownership patterns. `*` crosses directory separators, so `tests_qa/*` covers
    nested paths too, and a pattern ending in `/*` also owns the directory itself, so a role may
    create it. An exact path is also a pattern. The hook in hooks/ownership_hook.py implements
    the same rule and a test keeps the two in agreement."""
    for pattern in patterns:
        if path == pattern or fnmatch.fnmatchcase(path, pattern):
            return True
        if pattern.endswith("/*") and path == pattern[:-2]:
            return True
    return False


def out_of_scope(changed: list[str], allowed: list[str]) -> list[str]:
    return [path for path in changed if not matches(path, allowed)]


def copy_tree(src: Path, dst: Path) -> None:
    """Copy a tree without caches. The destination must not exist."""
    shutil.copytree(src, dst, symlinks=False,
                    ignore=shutil.ignore_patterns(*IGNORED_DIRS, *("*" + s for s in IGNORED_SUFFIXES)))


def restore(work: Path, before_copy: Path, before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Undo every change an attempt made, using the copy taken before it ran.

    Returns the restored paths. Raises Blocked if the result still differs from `before`."""
    changed = changes(before, after)
    for path in sorted(changed, key=lambda p: (p not in before, -p.count("/"))):
        target = work / path
        if path in before:
            source = before_copy / path
            if before[path] == "dir":
                if target.exists() and not target.is_dir():
                    target.unlink()
                target.mkdir(parents=True, exist_ok=True)
                target.chmod(source.stat().st_mode & 0o7777)
            else:
                if target.is_dir():
                    shutil.rmtree(target)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
        else:
            if target.is_symlink() or target.is_file():
                target.unlink()
            elif target.is_dir():
                shutil.rmtree(target)
    if snapshot(work) != before:
        raise Blocked("Working copy could not be restored to its pre-attempt state")
    return changed


def unified_diff(template: Path, work: Path) -> str:
    """Diff of the working copy against the run's original copy, for files only."""
    import difflib

    lines: list[str] = []
    before, after = snapshot(template), snapshot(work)
    for path in sorted(before.keys() | after.keys()):
        old_entry, new_entry = before.get(path), after.get(path)
        if old_entry == new_entry or "dir" in (old_entry, new_entry):
            continue
        old = (template / path).read_text(errors="replace").splitlines(True) if old_entry else []
        new = (work / path).read_text(errors="replace").splitlines(True) if new_entry else []
        lines.extend(difflib.unified_diff(old, new, fromfile=f"original/{path}", tofile=f"work/{path}"))
    return "".join(lines)


def git_style_diff(original: Path, work: Path) -> str:
    """A patch `git apply` accepts, made by `git diff --no-index --binary` over cache-free copies.

    git handles what a text differ gets wrong: files without a final newline, CRLF, non-UTF-8 and
    binary content, and mode changes. Without git a text-only fallback is used."""
    import re
    import subprocess
    import tempfile

    git = shutil.which("git")
    if not git:
        return _text_diff(original, work)
    with tempfile.TemporaryDirectory(prefix="four-roles-diff-") as tmp:
        copy_tree(Path(original), Path(tmp) / "a")
        copy_tree(Path(work), Path(tmp) / "b")
        proc = subprocess.run([git, "-c", "core.quotepath=false", "-c", "diff.noprefix=false", "diff",
                               "--no-index", "--binary", "--no-color", "--no-ext-diff", "a", "b"],
                              cwd=tmp, capture_output=True)
    if proc.returncode not in (0, 1):
        raise Blocked(f"git diff failed: {proc.stderr.decode(errors='replace').strip()}")
    text = proc.stdout.decode("utf-8", errors="surrogateescape")
    # Added files carry the b/ copy on both sides of the header, deleted files the a/ copy, so accept either.
    text = re.sub(r"^diff --git a/[ab]/(.*) b/[ab]/(.*)$", r"diff --git a/\1 b/\2", text, flags=re.M)
    text = re.sub(r"^--- a/[ab]/", "--- a/", text, flags=re.M)
    text = re.sub(r"^\+\+\+ b/[ab]/", "+++ b/", text, flags=re.M)
    text = re.sub(r"^(rename|copy) (from|to) (a|b)/", r"\1 \2 ", text, flags=re.M)
    return text


def _text_diff(original: Path, work: Path) -> str:
    """Fallback when git is missing: text files with a final newline only, no modes, no binaries."""
    import difflib

    before, after = snapshot(original), snapshot(work)
    chunks: list[str] = []
    for path in sorted(before.keys() | after.keys()):
        old_entry, new_entry = before.get(path), after.get(path)
        if old_entry == new_entry or "dir" in (old_entry, new_entry):
            continue
        old = (original / path).read_text(errors="replace").splitlines(True) if old_entry else []
        new = (work / path).read_text(errors="replace").splitlines(True) if new_entry else []
        header = [f"diff --git a/{path} b/{path}\n"]
        if not old_entry:
            header.append("new file mode 100644\n")
        if not new_entry:
            header.append("deleted file mode 100644\n")
        body = difflib.unified_diff(old, new, fromfile=f"a/{path}" if old_entry else "/dev/null",
                                    tofile=f"b/{path}" if new_entry else "/dev/null")
        chunks.append("".join(header) + "".join(body))
    return "".join(chunks)


def relative_within(root: Path, raw: str) -> str:
    """Resolve a path a worker named and return it relative to root, or raise Blocked."""
    candidate = Path(raw) if os.path.isabs(raw) else root / raw
    real_root = os.path.realpath(root)
    real_parent = os.path.realpath(candidate.parent)
    target = os.path.join(real_parent, candidate.name)
    rel = os.path.relpath(target, real_root)
    if rel.startswith("..") or os.path.isabs(rel):
        raise Blocked(f"Path escapes the working copy: {raw}")
    return Path(rel).as_posix()


SUSPICIOUS = (
    ("os._exit", "exits the interpreter without running test reporting"),
    ("atexit", "registers code to run at interpreter exit"),
    ("sys.modules", "manipulates loaded modules"),
    ("builtins", "touches the builtins module"),
    ("__import__", "imports dynamically"),
    ("subprocess", "spawns processes from application or test code"),
    ("unittest.TextTestRunner", "drives the test runner from inside the code under test"),
    ("TestResult", "touches unittest result objects"),
    ("FOUR_ROLES_UNIT_RESULT", "names the unit-evidence marker"),
    ("result.json", "names the unit-evidence result file"),
)


def tripwire(work: Path, paths: list[str]) -> list[str]:
    """Heuristic scan of changed Python files for constructs that could tamper with the evidence.

    Advisory only: it is shown to the Reviewer and in `show`, never used as a gate. A determined
    forger can evade a string match; an honest worker almost never trips it."""
    notes = []
    for path in paths:
        target = work / path
        if not path.endswith(".py") or not target.is_file():
            continue
        text = target.read_text(errors="replace")
        for token, why in SUSPICIOUS:
            if token in text:
                notes.append(f"{path}: contains {token!r} ({why})")
    return notes

