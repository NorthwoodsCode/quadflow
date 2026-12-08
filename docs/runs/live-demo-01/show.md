# Artifacts for run live-demo-01: Trim customer names

Original code: dir demo

## Requirements
- display_name strips surrounding whitespace: '  Ada Okafor  ' -> 'Ada Okafor'
- Empty, whitespace-only and None names are greeted as Guest
- Plain names are unchanged
- python3 -B -m shop customers name '  Ada  ' prints Ada

## Diff against the original code

--- original/shop/customers.py
+++ work/shop/customers.py
@@ -4,4 +4,4 @@
 
 def display_name(name: str | None) -> str:
     """The name to greet a customer by. Anonymous customers are greeted as Guest."""
-    return name or "Guest"
+    return (name or "").strip() or "Guest"
--- original/tests/qa/test_trim_names.py
+++ work/tests/qa/test_trim_names.py
@@ -0,0 +1,38 @@
+import subprocess
+import sys
+import unittest
+from pathlib import Path
+
+from shop.customers import display_name
+
+ROOT = Path(__file__).resolve().parents[2]
+
+
+class TrimNameTests(unittest.TestCase):
+    def test_plain_unchanged(self):
+        self.assertEqual(display_name("Ada Okafor"), "Ada Okafor")
+
+    def test_padded_is_stripped(self):
+        self.assertEqual(display_name("  Ada Okafor  "), "Ada Okafor")
+
+    def test_tabs_and_newlines_stripped(self):
+        self.assertEqual(display_name("\t Ada\n"), "Ada")
+
+    def test_inner_space_kept(self):
+        self.assertEqual(display_name(" Ada  Okafor "), "Ada  Okafor")
+
+    def test_empty_is_guest(self):
+        self.assertEqual(display_name(""), "Guest")
+
+    def test_whitespace_is_guest(self):
+        self.assertEqual(display_name("   "), "Guest")
+
+    def test_none_is_guest(self):
+        self.assertEqual(display_name(None), "Guest")
+
+
+class TrimNameCliTests(unittest.TestCase):
+    def test_cli_padded(self):
+        result = subprocess.run([sys.executable, "-B", "-m", "shop", "customers", "name", "  Ada  "],
+                                capture_output=True, text=True, cwd=ROOT, timeout=30)
+        self.assertEqual(result.stdout, "Ada\n")


## QA tests (tests/qa/)

### tests/qa/test_trim_names.py

import subprocess
import sys
import unittest
from pathlib import Path

from shop.customers import display_name

ROOT = Path(__file__).resolve().parents[2]


class TrimNameTests(unittest.TestCase):
    def test_plain_unchanged(self):
        self.assertEqual(display_name("Ada Okafor"), "Ada Okafor")

    def test_padded_is_stripped(self):
        self.assertEqual(display_name("  Ada Okafor  "), "Ada Okafor")

    def test_tabs_and_newlines_stripped(self):
        self.assertEqual(display_name("\t Ada\n"), "Ada")

    def test_inner_space_kept(self):
        self.assertEqual(display_name(" Ada  Okafor "), "Ada  Okafor")

    def test_empty_is_guest(self):
        self.assertEqual(display_name(""), "Guest")

    def test_whitespace_is_guest(self):
        self.assertEqual(display_name("   "), "Guest")

    def test_none_is_guest(self):
        self.assertEqual(display_name(None), "Guest")


class TrimNameCliTests(unittest.TestCase):
    def test_cli_padded(self):
        result = subprocess.run([sys.executable, "-B", "-m", "shop", "customers", "name", "  Ada  "],
                                capture_output=True, text=True, cwd=ROOT, timeout=30)
        self.assertEqual(result.stdout, "Ada\n")


## Observed verification
- baseline (unittest): ok  tests on disk 23, counts {'discovered': 23, 'errors': 0, 'expected_failures': 0, 'failures': 0, 'skipped': 0, 'tests_run': 23, 'unexpected_successes': 0}
- acceptance (acceptance): ok
    - plain: ok  expected 'Ada Okafor'
    - padded: ok  expected 'Ada Okafor'
    - empty: ok  expected 'Guest'
    - whitespace: ok  expected 'Guest'
    - none: ok  expected 'Guest'
    - cli_padded: ok  expected 'Ada\n'
- qa (unittest): ok  tests on disk 8, counts {'discovered': 8, 'errors': 0, 'expected_failures': 0, 'failures': 0, 'skipped': 0, 'tests_run': 8, 'unexpected_successes': 0}
- mutation (unittest): ok  tests on disk 8, counts {'discovered': 8, 'errors': 0, 'expected_failures': 0, 'failures': 5, 'skipped': 0, 'tests_run': 8, 'unexpected_successes': 0}
    - QA tests fail on the original template: True

## Latest review (PASSED)

The one-line fix in display_name meets every requirement. The QA tests cover each case, and 5 of the 8 fail on the original code.

Findings:
- shop/customers.py: `(name or "").strip() or "Guest"` handles None, empty and whitespace-only names as Guest, strips padded names, and leaves plain names unchanged.
- shop/cli.py:55 prints display_name(args.name), so the CLI path returns 'Ada' for '  Ada  '.
- tests/qa/test_trim_names.py covers plain, padded, tabs and newlines, inner spaces kept, empty, whitespace, None, and the CLI case.
- The mutation check showed 5 of 8 QA tests failing on the template, so the tests would catch the original bug and a regression of the fix.
- The subprocess use in the tests is benign: a fixed argv, cwd set to the project root, and a timeout.
- The change stays in scope: one source line and one new test file.

Evidence:
- Read shop/cli.py and shop/customers.py via Grep
- Reviewed the diff
- Observed checks: baseline 23 passed, acceptance 6/6 passed, qa 8 passed, mutation 5 failures on the template

## Writes denied by the ownership hook
- none

## Tool calls denied by the CLI
- none

## Constructs worth a second look (heuristic, advisory)
- QA #1: tests/qa/test_trim_names.py: contains 'subprocess' (spawns processes from application or test code)

## Worker sessions
- SCOUT #1: 7 turns, 12.2 s, $0.0489
- BUILDER #1: 4 turns, 7.0 s, $0.0394
- QA #1: 7 turns, 10.8 s, $0.0386
- REVIEWER #1: 4 turns, 11.0 s, $0.0395

## Approval

Verified snapshot: 885f3f09bdb415566586ea583084c117fbf322c78ee718f3982db5bab37e659b

    python3 -B -m quadflow approve live-demo-01 --snapshot 885f3f09bdb415566586ea583084c117fbf322c78ee718f3982db5bab37e659b
