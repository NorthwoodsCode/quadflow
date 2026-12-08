"""Orchestrator-run verification inside bubblewrap. Fail closed; no unrestricted fallback.

Workers never run checks. After a stage the orchestrator runs the configured checks against the
working copy with no network, read-only mounts and resource limits, then records exit codes,
output and parsed evidence. Exit code 0 is never enough on its own.

Check kinds: `unittest` (a folder of flat test files, counted on disk and run in a child),
`acceptance` (a task-owned black-box script that prints JSON cases), and `command` (any argv the
project itself uses, judged by exit code and an optional output substring).
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
from pathlib import Path

from .errors import Blocked, Infrastructure
from .process import run
from .workspace import copy_tree, digest, matches, snapshot

MARKER = "FOUR_ROLES_UNIT_RESULT="
PYTHON = "/usr/bin/python3"
DEFAULT_PATH = "/usr/bin:/bin"
COUNT_KEYS = {"discovered", "tests_run", "failures", "errors", "skipped", "expected_failures",
              "unexpected_successes"}


def bwrap_base() -> list[str]:
    executable = shutil.which("bwrap")
    if not executable:
        raise Infrastructure("bubblewrap (bwrap) is not installed; install it, then run doctor")
    return [executable, "--die-with-parent", "--new-session", "--unshare-user", "--unshare-pid",
            "--unshare-ipc", "--unshare-uts", "--unshare-net", "--cap-drop", "ALL"]


def sandbox_argv(work: Path, shared_checks: Path, task_checks: Path, argv: list[str],
                 sandbox: dict | None = None) -> list[str]:
    sandbox = sandbox or {}
    command = bwrap_base() + ["--ro-bind", "/usr", "/usr"]
    for name in ("bin", "lib", "lib64", "sbin"):
        source = Path("/") / name
        if source.is_symlink():
            command += ["--symlink", os.readlink(source), str(source)]
        elif source.exists():
            command += ["--ro-bind", str(source), str(source)]
    if Path("/etc/alternatives").is_dir():
        # Debian-family systems route commands such as awk through symlinks under /etc/alternatives.
        command += ["--ro-bind", "/etc/alternatives", "/etc/alternatives"]
    for bind in sandbox.get("extra_ro_binds", []):
        host, inside = bind.split(":", 1)
        command += ["--ro-bind", host, inside]
    command += ["--proc", "/proc", "--dev", "/dev", "--size", "67108864", "--tmpfs", "/tmp", "--dir", "/home",
                "--ro-bind", str(work), "/work", "--ro-bind", str(shared_checks), "/checks",
                "--ro-bind", str(task_checks), "/task_checks", "--chdir", "/work", "--clearenv",
                "--setenv", "PATH", sandbox.get("path") or DEFAULT_PATH, "--setenv", "HOME", "/tmp",
                "--setenv", "LC_ALL", "C.UTF-8"]
    if not Path("/usr/bin/prlimit").is_file():
        raise Infrastructure("/usr/bin/prlimit is required to bound verification")
    return command + ["--", "/usr/bin/prlimit", "--cpu=60", "--as=1073741824", "--fsize=4194304",
                      "--nofile=128", "--", *argv]


def probe(shared_checks: Path) -> str:
    """Run the same restrictions once with a known program before any model is involved."""
    code = ("import pathlib,socket\n"
            "try:\n pathlib.Path('/work/marker').write_text('bad'); raise SystemExit('work writable')\n"
            "except OSError: pass\n"
            "assert not any(pathlib.Path('/home').iterdir())\n"
            "s=socket.socket(); s.settimeout(.2)\n"
            "try:\n s.connect(('1.1.1.1',443)); raise SystemExit('network reachable')\n"
            "except OSError: pass\n"
            "print('sandbox probe passed')\n")
    with tempfile.TemporaryDirectory(prefix="four-roles-probe-") as folder:
        work = Path(folder) / "work"
        work.mkdir()
        (work / "marker").write_text("unchanged")
        result = run(sandbox_argv(work, shared_checks, shared_checks, [PYTHON, "-I", "-B", "-c", code]),
                     folder, 20)
    if result.exit_code != 0 or result.timed_out or result.cancelled:
        raise Infrastructure("Verification sandbox unavailable: " + (result.stderr or result.stdout).strip())
    return "available: read-only mounts, empty home, no network"


def check_argv(check: dict) -> list[str]:
    if check["kind"] == "unittest":
        argv = [PYTHON, "-I", "-B", "/checks/unit_runner.py", "/work", check["folder"]]
        for name in check.get("exclude", []):
            argv += ["--exclude", name]
        return argv
    if check["kind"] == "acceptance":
        return [PYTHON, "-I", "-B", f"/task_checks/{check['script']}", "/work", "/checks"]
    return list(check["argv"])


def unit_evidence(stdout: str) -> dict:
    lines = [line[len(MARKER):] for line in stdout.splitlines() if line.startswith(MARKER)]
    if len(lines) != 1:
        raise ValueError(f"expected exactly one {MARKER} line, found {len(lines)}")
    evidence = json.loads(lines[0])
    required = {"folder", "ast_count", "completed", "child_exit", "counts", "reason", "passed"}
    if not isinstance(evidence, dict) or set(evidence) != required:
        raise ValueError("malformed unit evidence")
    if evidence["counts"] is not None and (not isinstance(evidence["counts"], dict)
                                           or set(evidence["counts"]) != COUNT_KEYS):
        raise ValueError("malformed unit counts")
    return evidence


def unit_passed(evidence: dict) -> bool:
    counts = evidence["counts"] or {}
    return bool(evidence["completed"] and evidence["child_exit"] == 0 and evidence["ast_count"] > 0
                and counts.get("tests_run") == evidence["ast_count"]
                and all(counts.get(k) == 0 for k in COUNT_KEYS - {"discovered", "tests_run"}))


def unit_sensitive(evidence: dict) -> bool:
    """True when the tests ran completely and at least one failed by assertion: they notice the bug.
    Errors (an import that only exists in the fix, a typo) do not count as noticing anything."""
    counts = evidence["counts"] or {}
    return bool(evidence["completed"] and evidence["ast_count"] > 0
                and counts.get("tests_run") == evidence["ast_count"] and counts.get("failures", 0) > 0)


def acceptance_evidence(stdout: str, expected_names: list[str]) -> list[dict]:
    cases = json.loads(stdout)
    if not isinstance(cases, list) or [c.get("name") for c in cases if isinstance(c, dict)] != expected_names:
        raise ValueError("acceptance output does not list the contract's cases in order")
    for case in cases:
        if type(case.get("passed")) is not bool:
            raise ValueError("acceptance case without a boolean passed flag")
    return cases


class Verifier:
    def __init__(self, shared_checks: Path):
        self.shared_checks = Path(shared_checks)

    def probe(self) -> str:
        return probe(self.shared_checks)

    def command(self, work: Path, task_dir: Path, argv: list[str], config: dict) -> list[str]:
        """Wrap a check command in the sandbox. Tests override this to run checks directly."""
        return sandbox_argv(work, self.shared_checks, task_dir / "checks", argv, config.get("sandbox"))

    def _execute(self, work: Path, task_dir: Path, name: str, check: dict, task: dict, config: dict,
                 log_dir: Path) -> dict:
        log_dir.mkdir(parents=True, exist_ok=True)
        argv = check_argv(check)
        result = run(self.command(work, task_dir, argv, config), work, config["limits"]["check_timeout_seconds"],
                     log_dir=log_dir)
        if result.timed_out or result.cancelled:
            raise Infrastructure(f"check {name}: {result.reason}")
        if result.exit_code and ("bwrap:" in result.stderr or "prlimit:" in result.stderr):
            raise Infrastructure(f"check {name}: sandbox failure: {result.stderr.strip()[-500:]}")
        record = {"name": name, "kind": check["kind"], "argv": argv, "exit_code": result.exit_code,
                  "stdout": result.stdout, "stderr": result.stderr[-20000:], "evidence": None,
                  "passed": False, "evidence_error": None}
        try:
            if check["kind"] == "unittest":
                record["evidence"] = unit_evidence(result.stdout)
                record["passed"] = result.exit_code == 0 and unit_passed(record["evidence"])
            elif check["kind"] == "acceptance":
                record["evidence"] = acceptance_evidence(result.stdout, task["acceptance_cases"])
                record["passed"] = result.exit_code == 0 and all(c["passed"] for c in record["evidence"])
            else:
                expected, marker = check.get("expect_exit", 0), check.get("expect_output")
                output = result.stdout + result.stderr
                matched = None if marker is None else (marker in output)
                forbidden = [text for text in check.get("forbid_output", []) if text in output]
                record["evidence"] = {"expected_exit": expected, "expect_output": marker, "output_matched": matched,
                                      "forbidden_output_seen": forbidden,
                                      "fail_output_seen": (check["fail_output"] in output) if check.get("fail_output") else None}
                record["passed"] = result.exit_code == expected and matched is not False and not forbidden
        except (ValueError, TypeError) as error:
            record["evidence_error"] = str(error)
        return record

    def run_checks(self, work: Path, task_dir: Path, config: dict, task: dict, names: list[str],
                   log_dir: Path) -> dict:
        """Run named checks against the working copy. The copy must not change while they run."""
        before = snapshot(work)
        checks = {}
        for name in names:
            checks[name] = self._execute(work, task_dir, name, config["checks"][name], task, config, log_dir / name)
        if snapshot(work) != before:
            raise Blocked("Working copy changed while checks were running")
        return {"snapshot": digest(before), "checks": checks,
                "passed": all(c["passed"] for c in checks.values())}

    def mutation_check(self, work: Path, original: Path, task_dir: Path, config: dict, task: dict,
                       log_dir: Path) -> dict:
        """Run the QA check against the original code with QA's files laid over it. It must fail."""
        qa = config["checks"][config["qa_check"]]
        qa_paths = config["roles"]["QA"]["allowed_paths"]
        with tempfile.TemporaryDirectory(prefix="four-roles-mutation-") as tmp:
            base = Path(tmp) / "original"
            copy_tree(original, base)
            current = snapshot(work)
            for rel in sorted(snapshot(base), key=lambda r: -r.count("/")):
                # QA-owned paths that QA deleted must not linger in the mutation base.
                if matches(rel, qa_paths) and rel not in current:
                    target = base / rel
                    if target.is_dir():
                        shutil.rmtree(target, ignore_errors=True)
                    elif target.exists():
                        target.unlink()
            overlaid = 0
            for rel, entry in current.items():
                if not matches(rel, qa_paths):
                    continue
                target = base / rel
                if entry == "dir":
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(work / rel, target)
                    overlaid += 1
            if overlaid == 0:
                record = {"name": "mutation", "kind": qa["kind"], "argv": [], "exit_code": None, "stdout": "",
                          "stderr": "QA changed none of the files it owns", "evidence": None,
                          "passed": False, "evidence_error": "no QA files to test against the original"}
            else:
                record = self._execute(base, task_dir, "mutation", qa, task, config, log_dir / "mutation")
        record["name"] = "mutation"
        if qa["kind"] == "unittest":
            record["sensitive"] = bool(record["evidence"] and unit_sensitive(record["evidence"]))
        else:
            # A command check notices the bug only if it exits unexpectedly AND prints its own failure marker,
            # so a crash or an import error does not count as sensitivity.
            expected = qa.get("expect_exit", 0)
            evidence = record.get("evidence") or {}
            record["sensitive"] = (record["exit_code"] is not None and record["exit_code"] != expected
                                   and evidence.get("fail_output_seen") is True)
        record["passed"] = record["sensitive"]
        return record

    def initial_validation(self, work: Path, task_dir: Path, config: dict, task: dict, log_dir: Path) -> dict:
        """Prove the starting code is what the contract says before spending a single model call."""
        builder_names = config["stage_checks"].get("BUILDER", [])
        acceptance = [n for n in builder_names if config["checks"][n]["kind"] == "acceptance"]
        baseline = [n for n in builder_names if config["checks"][n]["kind"] != "acceptance"]
        result = self.run_checks(work, task_dir, config, task, baseline + acceptance, log_dir)
        for name in baseline:
            if not result["checks"][name]["passed"]:
                raise Blocked(f"The starting code does not pass its baseline check {name}; "
                              "fix the contract or the code before running roles")
        for name in acceptance:
            record = result["checks"][name]
            if record.get("evidence_error") or record["evidence"] is None:
                raise Blocked(f"The acceptance check {name} produced no readable evidence "
                              f"({record.get('evidence_error') or 'no output'}); see its stderr log")
            cases = record["evidence"]
            failing = [c["name"] for c in cases if not c["passed"]]
            if failing != task["expected_initial_failures"]:
                raise Blocked(f"The starting code fails acceptance cases {failing}, but the contract "
                              f"expects {task['expected_initial_failures']}")
        return result
