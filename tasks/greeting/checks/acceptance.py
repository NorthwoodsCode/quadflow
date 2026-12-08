"""Fixed black-box acceptance checker for the greeting task. Workers cannot edit this file.

Every case runs the CLI and the callable in separate child processes, so the checked code never
runs in this process and cannot forge the verdict. Prints one JSON list; exit 0 only if all pass.
"""
import json
import subprocess
import sys
from pathlib import Path

CASES = [("default", None, "Hello, World!"), ("name", "Brandon", "Hello, Brandon!"),
         ("padded_name", "  Brandon  ", "Hello, Brandon!"), ("empty", "", "Hello, World!"),
         ("whitespace", "   ", "Hello, World!")]


def main() -> int:
    root = Path(sys.argv[1])
    helper = Path(__file__).with_name("call_greet.py")
    results = []
    for name, argument, expected in CASES:
        cli = [sys.executable, "-I", "-B", str(root / "app/greeting.py")]
        if argument is not None:
            cli.append(argument)
        callable_cmd = [sys.executable, "-I", "-B", str(helper), str(root),
                        json.dumps([] if argument is None else [argument])]
        try:
            p = subprocess.run(cli, capture_output=True, text=True, timeout=10)
            c = subprocess.run(callable_cmd, capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired:
            results.append({"name": name, "input": argument, "expected": expected,
                            "passed": False, "error": "timeout"})
            continue
        cli_passed = p.returncode == 0 and p.stdout == expected + "\n"
        callable_passed = c.returncode == 0 and c.stdout == json.dumps(expected) + "\n"
        results.append({"name": name, "input": argument, "expected": expected,
                        "cli_stdout": p.stdout, "cli_stderr": p.stderr[-2000:], "cli_exit": p.returncode,
                        "callable_stdout": c.stdout, "callable_stderr": c.stderr[-2000:],
                        "callable_exit": c.returncode, "cli_passed": cli_passed,
                        "callable_passed": callable_passed, "passed": cli_passed and callable_passed})
    print(json.dumps(results))
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
