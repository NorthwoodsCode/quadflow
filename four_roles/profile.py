"""Profile loading and validation. The profile and the task contract are the only configuration.

A profile names a task directory, the tools of each role, the checks and which stage runs them,
the limits, and optional sandbox mounts. A task directory holds the contract: `task.json`, a
`checks/` folder with the acceptance script, and either a `template/` to copy or a `source` that
names a directory or a git ref to export. The contract may override allowed paths, checks and
stage checks, so one profile serves many tickets. Pointing the engine at another project means
writing a task directory, not changing the engine.
"""
from __future__ import annotations

import json
from pathlib import Path

from .claude_cli import PERMITTED_TOOLS, READ_TOOLS, WRITE_TOOLS
from .errors import Blocked

ROLES = ("SCOUT", "BUILDER", "QA", "REVIEWER")
PROVIDERS = ("claude", "scripted")
LIMITS = ("worker_timeout_seconds", "check_timeout_seconds", "max_repair_cycles", "max_invocations")
CHECK_KINDS = ("unittest", "acceptance", "command")
OVERRIDABLE = ("allowed_paths", "checks", "stage_checks", "qa_check")


def read_json(path: Path) -> object:
    if Path(path).is_symlink():
        raise Blocked(f"Unexpected symlink: {path}")
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        raise Blocked(f"Cannot read JSON at {path}: {error}") from None


def _relative(value: object, label: str) -> str:
    if not isinstance(value, str) or not value or value.startswith(("/", "..")) or "/.." in value or "\\" in value:
        raise Blocked(f"{label} must be a relative path without '..'")
    return value


def load_profile(root: Path, path: Path, provider_override: str | None = None,
                 task_override: str | None = None) -> dict:
    config = read_json(path)
    if not isinstance(config, dict):
        raise Blocked("Profile must be a JSON object")
    config = json.loads(json.dumps(config))  # a private copy
    if provider_override:
        config["provider"] = provider_override
    if task_override:
        config["task"] = task_override
    if config.get("provider") not in PROVIDERS:
        raise Blocked(f"provider must be one of {PROVIDERS}")
    task_rel = _relative(config.get("task"), "task")
    task_dir = root / task_rel
    if not (task_dir / "task.json").is_file():
        raise Blocked(f"task must name a directory under the project with task.json: {task_rel}")
    task = validate_task(read_json(task_dir / "task.json"), task_dir, root)
    for key, value in task.get("profile_overrides", {}).items():
        if key == "allowed_paths":
            for role, paths in value.items():
                config.setdefault("roles", {}).setdefault(role, {})["allowed_paths"] = paths
        else:
            config[key] = value
    validate_config(config, task_dir, root)
    config["_task_dir"] = task_rel
    return config


def validate_config(config: dict, task_dir: Path, root: Path) -> None:
    roles = config.get("roles")
    if not isinstance(roles, dict) or set(roles) != set(ROLES):
        raise Blocked(f"roles must define exactly {ROLES}")
    for role, spec in roles.items():
        if not isinstance(spec, dict):
            raise Blocked(f"role {role} must be an object")
        tools = spec.get("tools")
        if not isinstance(tools, list) or not tools or any(t not in PERMITTED_TOOLS for t in tools):
            raise Blocked(f"role {role}: tools must be a non-empty subset of {PERMITTED_TOOLS}")
        if not any(t in READ_TOOLS for t in tools):
            raise Blocked(f"role {role}: at least one read tool is required")
        allowed = spec.get("allowed_paths")
        if not isinstance(allowed, list) or any(not isinstance(p, str) or not p or p.startswith(("/", "..")) for p in allowed):
            raise Blocked(f"role {role}: allowed_paths must be relative patterns")
        writes = any(t in WRITE_TOOLS for t in tools)
        if writes != bool(allowed):
            raise Blocked(f"role {role}: write tools and allowed_paths must be given together or not at all")
        if role in ("SCOUT", "REVIEWER") and writes:
            raise Blocked(f"role {role} is read-only by design")
        for key in ("model", "effort"):
            value = spec.get(key)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise Blocked(f"role {role}: {key} must be null or a non-empty string")
    checks = config.get("checks")
    if not isinstance(checks, dict) or not checks:
        raise Blocked("checks must be a non-empty object")
    for name, check in checks.items():
        if not isinstance(check, dict) or check.get("kind") not in CHECK_KINDS:
            raise Blocked(f"check {name}: kind must be one of {CHECK_KINDS}")
        if check["kind"] == "unittest":
            _relative(check.get("folder"), f"check {name}: folder")
            exclude = check.get("exclude", [])
            if not isinstance(exclude, list) or any(not isinstance(e, str) or "/" in e for e in exclude):
                raise Blocked(f"check {name}: exclude must list file names")
        elif check["kind"] == "acceptance":
            script = check.get("script")
            if not isinstance(script, str) or "/" in script or not (task_dir / "checks" / script).is_file():
                raise Blocked(f"check {name}: script must be a file in {task_dir / 'checks'}")
        else:
            argv = check.get("argv")
            if not isinstance(argv, list) or not argv or any(not isinstance(a, str) for a in argv):
                raise Blocked(f"check {name}: argv must be a non-empty list of strings")
            if type(check.get("expect_exit", 0)) is not int:
                raise Blocked(f"check {name}: expect_exit must be an integer")
            for key in ("expect_output", "fail_output"):
                if check.get(key) is not None and (not isinstance(check[key], str) or not check[key]):
                    raise Blocked(f"check {name}: {key} must be a non-empty string")
            forbid = check.get("forbid_output", [])
            if not isinstance(forbid, list) or any(not isinstance(t, str) or not t for t in forbid):
                raise Blocked(f"check {name}: forbid_output must list non-empty strings")
    stage_checks = config.get("stage_checks")
    if not isinstance(stage_checks, dict) or any(r not in ROLES for r in stage_checks):
        raise Blocked("stage_checks must map roles to lists of check names")
    for role, names in stage_checks.items():
        if not isinstance(names, list) or any(n not in checks for n in names):
            raise Blocked(f"stage_checks.{role} names an unknown check")
    if not any(checks[n]["kind"] == "acceptance" for n in stage_checks.get("BUILDER", [])):
        raise Blocked("BUILDER stage must run at least one acceptance check")
    qa_check = config.get("qa_check")
    if qa_check not in checks or checks[qa_check]["kind"] not in ("unittest", "command"):
        raise Blocked("qa_check must name a unittest or command check")
    if qa_check not in stage_checks.get("QA", []):
        raise Blocked("the QA stage must run qa_check")
    qa_paths = roles["QA"]["allowed_paths"]
    if checks[qa_check]["kind"] == "unittest":
        folder = checks[qa_check]["folder"]
        if not any(p in (folder, folder + "/*") or p.startswith(folder + "/") for p in qa_paths):
            raise Blocked("QA must own its test folder through allowed_paths")
    else:
        if not qa_paths:
            raise Blocked("QA must own some path when qa_check is a command")
        if not checks[qa_check].get("fail_output"):
            raise Blocked("a command qa_check must declare fail_output, the text it prints when its tests fail")
    if not isinstance(config.get("qa_tests_must_fail_on_template"), bool):
        raise Blocked("qa_tests_must_fail_on_template must be true or false")
    limits = config.get("limits")
    if not isinstance(limits, dict) or set(limits) != set(LIMITS):
        raise Blocked(f"limits must define exactly {LIMITS}")
    for key, value in limits.items():
        if type(value) is not int or value < 0 or (key != "max_repair_cycles" and value <= 0):
            raise Blocked(f"limits.{key} must be a positive integer")
    if not isinstance(config.get("require_subscription_auth"), bool):
        raise Blocked("require_subscription_auth must be true or false")
    sandbox = config.get("sandbox", {})
    if not isinstance(sandbox, dict) or set(sandbox) - {"extra_ro_binds", "path"}:
        raise Blocked("sandbox may only set extra_ro_binds and path")
    for bind in sandbox.get("extra_ro_binds", []):
        if not isinstance(bind, str) or bind.count(":") != 1 or not all(part.startswith("/") for part in bind.split(":")):
            raise Blocked("sandbox.extra_ro_binds entries look like /host/path:/sandbox/path")
        if not Path(bind.split(":")[0]).exists():
            raise Blocked(f"sandbox bind source does not exist: {bind.split(':')[0]}")
    if sandbox.get("path") is not None and not isinstance(sandbox["path"], str):
        raise Blocked("sandbox.path must be a string")


def validate_task(task: object, task_dir: Path | None = None, root: Path | None = None) -> dict:
    if not isinstance(task, dict):
        raise Blocked("task.json must be an object")
    for key in ("title", "requirements", "acceptance_cases", "expected_initial_failures"):
        if key not in task:
            raise Blocked(f"task.json lacks {key}")
    if not isinstance(task["title"], str) or not task["title"].strip():
        raise Blocked("task title must be a non-empty string")
    for key in ("requirements", "acceptance_cases", "expected_initial_failures"):
        if not isinstance(task[key], list) or any(not isinstance(v, str) for v in task[key]):
            raise Blocked(f"task.{key} must be a list of strings")
    if not task["acceptance_cases"] or len(set(task["acceptance_cases"])) != len(task["acceptance_cases"]):
        raise Blocked("acceptance_cases must be unique and non-empty")
    if not task["expected_initial_failures"] or any(c not in task["acceptance_cases"] for c in task["expected_initial_failures"]):
        raise Blocked("expected_initial_failures must name acceptance cases, and the starting code must fail at least one")
    source = task.get("source")
    if source is not None:
        if not isinstance(source, dict) or source.get("kind") not in ("dir", "git"):
            raise Blocked("task.source.kind must be dir or git")
        _relative(source.get("path"), "task.source.path")
        if root is not None and not (root / source["path"]).is_dir():
            raise Blocked(f"task.source.path is not a directory under the project: {source['path']}")
        if source["kind"] == "git":
            if not isinstance(source.get("ref"), str) or not source["ref"].strip() or source["ref"].startswith("-"):
                raise Blocked("task.source.ref must be a git ref")
            if source.get("subdir") is not None:
                _relative(source["subdir"], "task.source.subdir")
    elif task_dir is not None and not (task_dir / "template").is_dir():
        raise Blocked(f"{task_dir} needs a template/ directory or a source in task.json")
    overrides = task.get("profile_overrides", {})
    if not isinstance(overrides, dict) or set(overrides) - set(OVERRIDABLE):
        raise Blocked(f"task.profile_overrides may only set {OVERRIDABLE}")
    if "allowed_paths" in overrides and (not isinstance(overrides["allowed_paths"], dict)
                                         or set(overrides["allowed_paths"]) - set(ROLES)):
        raise Blocked("task.profile_overrides.allowed_paths maps roles to pattern lists")
    return task
