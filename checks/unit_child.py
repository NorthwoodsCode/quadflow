"""Runs the unit tests of one folder in a child process and writes the counts to a result file.

Worker code is imported here, so nothing this process prints is trusted. The parent
(unit_runner.py) only believes the result file, and only if it is complete and consistent
with its own count of the tests on disk.
Usage: python3 -I -B unit_child.py ROOT FOLDER RESULT_PATH [--exclude FILE]...
"""
import json
import sys
import unittest
from pathlib import Path

root, folder, result_path = sys.argv[1], sys.argv[2], sys.argv[3]
excluded = set(sys.argv[5::2]) if len(sys.argv) > 4 else set()
start = Path(root) / folder
sys.path.insert(0, root)
sys.path.insert(0, str(start))
loader = unittest.defaultTestLoader
suite = unittest.TestSuite()
for file in sorted(start.glob("test*.py")):
    if file.name not in excluded:
        suite.addTests(loader.loadTestsFromName(file.stem))
result = unittest.TextTestRunner(verbosity=2, stream=sys.stderr).run(suite)
with open(result_path, "w", encoding="utf-8") as handle:
    json.dump({"discovered": suite.countTestCases(), "tests_run": result.testsRun,
               "failures": len(result.failures), "errors": len(result.errors),
               "skipped": len(result.skipped), "expected_failures": len(result.expectedFailures),
               "unexpected_successes": len(result.unexpectedSuccesses)}, handle)
sys.exit(0 if result.wasSuccessful() else 1)
