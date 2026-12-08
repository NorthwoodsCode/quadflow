"""Profile validation: the configuration surface must reject what the engine cannot enforce."""
import json
import unittest

from four_roles.engine import ROOT
from four_roles.errors import Blocked
from four_roles.profile import load_profile, validate_task
from tests.support import TempProject


class ProfileTests(TempProject):
    def load(self, mutate=None, name="greeting"):
        profile = json.loads(self.profile(name).read_text())
        if mutate:
            mutate(profile)
        path = self.root / "profiles/custom.json"
        path.write_text(json.dumps(profile))
        return load_profile(self.root, path)

    def test_shipped_profiles_load(self):
        for name in ("greeting", "discount"):
            config = load_profile(ROOT, ROOT / "profiles" / f"{name}.json")
            self.assertEqual(config["_task_dir"], f"tasks/{name}")
        scripted = load_profile(ROOT, ROOT / "profiles/greeting.json", "scripted")
        self.assertEqual(scripted["provider"], "scripted")

    def test_rejections(self):
        def set_path(keys, value):
            def mutate(profile):
                target = profile
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
            return mutate
        cases = {
            "unknown provider": set_path(["provider"], "codex"),
            "bash tool": set_path(["roles", "BUILDER", "tools"], ["Read", "Bash"]),
            "write tools without paths": set_path(["roles", "BUILDER", "allowed_paths"], []),
            "paths without write tools": set_path(["roles", "SCOUT", "allowed_paths"], ["app/*"]),
            "absolute allowed path": set_path(["roles", "BUILDER", "allowed_paths"], ["/etc/passwd"]),
            "reviewer may not write": lambda p: p["roles"]["REVIEWER"].update(
                tools=["Read", "Edit"], allowed_paths=["app/*"]),
            "unknown check kind": set_path(["checks", "qa", "kind"], "shell"),
            "qa folder not owned": set_path(["roles", "QA", "allowed_paths"], ["other/*"]),
            "builder stage without acceptance": set_path(["stage_checks", "BUILDER"], ["baseline"]),
            "qa stage without qa check": set_path(["stage_checks", "QA"], ["baseline", "acceptance"]),
            "missing limit": lambda p: p["limits"].pop("max_invocations"),
            "negative limit": set_path(["limits", "worker_timeout_seconds"], 0),
            "missing task": set_path(["task"], "tasks/nothing"),
            "script with slash": set_path(["checks", "acceptance", "script"], "../x.py"),
            "folder escaping": set_path(["checks", "qa", "folder"], "../b"),
            "unknown sandbox key": set_path(["sandbox"], {"network": True}),
            "bad bind": set_path(["sandbox"], {"extra_ro_binds": ["relative:/x"]}),
            "command without argv": set_path(["checks", "qa"], {"kind": "command", "argv": []}),
            "command qa check without fail_output": set_path(["checks", "qa"], {"kind": "command", "argv": ["/usr/bin/true"]}),
            "forbid_output not a list": set_path(["checks", "acceptance"], {"kind": "command", "argv": ["/usr/bin/true"], "forbid_output": "skipped"}),
            "missing role": lambda p: p["roles"].pop("QA"),
            "empty model": set_path(["roles", "SCOUT", "model"], ""),
            "mutation flag not boolean": set_path(["qa_tests_must_fail_on_template"], "yes"),
        }
        for label, mutate in cases.items():
            with self.subTest(label=label), self.assertRaises(Blocked):
                self.load(mutate)

    def test_task_validation(self):
        good = json.loads((ROOT / "tasks/greeting/task.json").read_text())
        validate_task(good)
        for label, bad in {"no title": dict(good, title=" "), "unknown failure": dict(good, expected_initial_failures=["nope"]),
                           "no failures": dict(good, expected_initial_failures=[]),
                           "duplicate cases": dict(good, acceptance_cases=["a", "a"]),
                           "requirements not strings": dict(good, requirements=[1])}.items():
            with self.subTest(label=label), self.assertRaises(Blocked):
                validate_task(bad)


if __name__ == "__main__":
    unittest.main()
