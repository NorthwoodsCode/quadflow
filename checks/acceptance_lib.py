"""Helpers for task acceptance checkers. Trusted code; it runs in the verification sandbox.

A checker builds a list of cases, each a dict with at least `name` and `passed`, prints the list as
one JSON line, and exits 0 only when every case passed. The checked project only ever runs in child
processes, so nothing it does can change the verdict.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


def call(root: str, shared_checks: str, target: str, args: list, timeout: int = 20) -> dict:
    """Run `module:function(*args)` of the project in a child process; see call.py for the result."""
    command = [sys.executable, "-I", "-B", str(Path(shared_checks) / "call.py"), root, target, json.dumps(args)]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"error": "Timeout", "message": f"no answer within {timeout}s"}
    try:
        return json.loads(proc.stdout)
    except ValueError:
        return {"error": "NoJSON", "message": (proc.stdout + proc.stderr)[-500:], "exit": proc.returncode}


def cli(root: str, argv: list[str], timeout: int = 20) -> dict:
    """Run the project's command line (`python3 -B -m <argv[0]> ...`) from the project root."""
    command = [sys.executable, "-B", "-m", *argv]
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=timeout, cwd=root)
    except subprocess.TimeoutExpired:
        return {"exit": None, "stdout": "", "stderr": f"no answer within {timeout}s"}
    return {"exit": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr[-2000:]}


def value_case(name: str, result: dict, expected, type_name: str | None = None) -> dict:
    """A case that passes when call() returned `expected` (and the given type, when named)."""
    passed = "error" not in result and result.get("value") == expected and (
        type_name is None or result.get("type") == type_name)
    return {"name": name, "expected": expected, "observed": result, "passed": passed}


def error_case(name: str, result: dict, error_name: str) -> dict:
    """A case that passes when call() ended with the named exception."""
    return {"name": name, "expected": f"raises {error_name}", "observed": result,
            "passed": result.get("error") == error_name}


def cli_case(name: str, result: dict, expected_stdout: str | None = None, expected_exit: int = 0,
             stdout_contains: str | None = None) -> dict:
    passed = result["exit"] == expected_exit
    if expected_stdout is not None:
        passed = passed and result["stdout"] == expected_stdout
    if stdout_contains is not None:
        passed = passed and stdout_contains in result["stdout"]
    return {"name": name, "expected": expected_stdout if expected_stdout is not None else stdout_contains,
            "cli_stdout": result["stdout"], "cli_stderr": result["stderr"], "cli_exit": result["exit"],
            "passed": passed}


def finish(cases: list[dict]) -> int:
    print(json.dumps(cases))
    return 0 if all(case["passed"] for case in cases) else 1
