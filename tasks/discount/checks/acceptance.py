"""Fixed acceptance checker for the discount task. Each case runs in a child process."""
import json
import subprocess
import sys
from pathlib import Path

CASES = [("under_threshold", 5000, 5000), ("just_under", 9999, 9999),
         ("exactly_threshold", 10000, 9000), ("over_threshold", 15000, 13500), ("zero", 0, 0)]


def main() -> int:
    root = Path(sys.argv[1])
    helper = Path(__file__).with_name("call_pricing.py")
    results = []
    for name, cents, expected in CASES:
        command = [sys.executable, "-I", "-B", str(helper), str(root), json.dumps(cents)]
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired:
            results.append({"name": name, "input": cents, "expected": expected, "passed": False,
                            "error": "timeout"})
            continue
        try:
            observed = json.loads(proc.stdout) if proc.returncode == 0 else None
        except ValueError:
            observed = None
        passed = (isinstance(observed, dict) and observed.get("type") == "int"
                  and observed.get("value") == expected)
        results.append({"name": name, "input": cents, "expected": expected, "observed": observed,
                        "stderr": proc.stderr[-2000:], "exit": proc.returncode, "passed": passed})
    print(json.dumps(results))
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
