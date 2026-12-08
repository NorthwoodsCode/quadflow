"""Trusted unit-test runner: counts tests without importing anything, then runs them in a child.

Why two processes: the tests import the worker's code, so anything printed by the process
that runs them can be forged by that code (for example a module that prints a perfect
summary at import time and exits). This parent never imports worker code. It counts test
methods with `ast`, runs the child, and reports the child's result file only when it exists,
is complete, and its tests_run equals the parent's own count. An early exit, a crash, or a
module that skips the tests therefore cannot look like a pass.

Residual: code that runs inside the child can still write a plausible result file on purpose.
That is why the acceptance checks, which never import worker code, are the gate that
matters; unit evidence is supporting evidence and the Reviewer sees the raw output.

Usage: python3 -I -B unit_runner.py ROOT FOLDER [--exclude FILE]...
Prints exactly one line to stdout: FOUR_ROLES_UNIT_RESULT=<json>. Test output goes to stderr.
Convention: test files are FOLDER/test*.py; test methods are `def test*` inside classes; no
test inheritance or dynamic test generation, since the count must match on disk. FOLDER may be
nested (tests/qa). Excluded files are neither counted nor run: a contract uses this to carve a
known-wrong test out of the baseline and hand it to QA.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

MARKER = "FOUR_ROLES_UNIT_RESULT="
COUNT_KEYS = ("discovered", "tests_run", "failures", "errors", "skipped", "expected_failures",
              "unexpected_successes")


def count_tests(folder: Path, excluded: set[str]) -> int:
    total = 0
    if not folder.is_dir():
        return 0
    for file in sorted(folder.glob("test*.py")):
        if file.name in excluded:
            continue
        try:
            tree = ast.parse(file.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            return -1
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                total += sum(1 for item in node.body
                             if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef))
                             and item.name.startswith("test"))
    return total


def main() -> int:
    root, folder = Path(sys.argv[1]), sys.argv[2]
    excluded = set(sys.argv[4::2])
    evidence = {"folder": folder, "ast_count": count_tests(root / folder, excluded), "completed": False,
                "child_exit": None, "counts": None, "reason": ""}
    if evidence["ast_count"] < 0:
        evidence["reason"] = "a test file has a syntax error"
    elif evidence["ast_count"] == 0:
        evidence["reason"] = "no test methods found on disk"
    else:
        with tempfile.TemporaryDirectory(prefix="four-roles-unit-") as tmp:
            result_path = os.path.join(tmp, "result.json")
            child = [sys.executable, "-I", "-B", str(Path(__file__).with_name("unit_child.py")),
                     str(root), folder, result_path]
            for name in sorted(excluded):
                child += ["--exclude", name]
            try:
                proc = subprocess.run(child, capture_output=True, text=True, timeout=120)
                evidence["child_exit"] = proc.returncode
                sys.stderr.write(proc.stdout)
                sys.stderr.write(proc.stderr)
            except subprocess.TimeoutExpired:
                evidence["reason"] = "child timed out"
                proc = None
            if proc is not None:
                try:
                    with open(result_path, encoding="utf-8") as handle:
                        counts = json.load(handle)
                    if not isinstance(counts, dict) or set(counts) != set(COUNT_KEYS) or any(
                            type(v) is not int or v < 0 for v in counts.values()):
                        raise ValueError("malformed result file")
                    evidence["counts"] = counts
                    if counts["tests_run"] != evidence["ast_count"]:
                        evidence["reason"] = (f"child ran {counts['tests_run']} tests but "
                                              f"{evidence['ast_count']} exist on disk")
                    else:
                        evidence["completed"] = True
                except (OSError, ValueError) as error:
                    evidence["reason"] = f"no complete result from the test process: {error}"
    counts = evidence["counts"] or {}
    passed = bool(evidence["completed"] and evidence["child_exit"] == 0 and all(
        counts.get(key) == 0 for key in COUNT_KEYS if key not in ("discovered", "tests_run")))
    evidence["passed"] = passed
    sys.stderr.flush()
    print(MARKER + json.dumps(evidence, sort_keys=True), flush=True)
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
