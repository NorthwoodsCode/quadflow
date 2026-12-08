"""Workers behind one small interface: the real Claude Code CLI, or scripted stand-ins.

The engine never cares which one it has. Tests and the offline demo use ScriptedWorker; a live
run uses ClaudeCodeWorker. Both edit the working copy themselves and return a report; the
engine then measures what actually changed and runs the checks.
"""
from __future__ import annotations

import importlib.util
import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

from . import claude_cli
from .errors import Infrastructure, InvalidReport
from .process import run

Behaviour = Callable[[dict, Path], dict]


@dataclass
class RoleResult:
    report: dict | None
    runtime: dict = field(default_factory=dict)
    error: str | None = None        # set for infrastructure failures
    invalid: str | None = None      # set when the worker finished but the report is unusable


class Worker(Protocol):
    def run(self, role: str, packet: dict, prompt: str, system_prompt: str, work: Path,
            attempt_dir: Path, config: dict) -> RoleResult: ...


class ClaudeCodeWorker:
    def __init__(self, root: Path, executable: str | None = None):
        self.root = Path(root)
        self.executable = executable

    def inspect(self) -> dict:
        return claude_cli.inspect(self.executable)

    def run(self, role: str, packet: dict, prompt: str, system_prompt: str, work: Path,
            attempt_dir: Path, config: dict) -> RoleResult:
        executable = self.executable or shutil.which("claude")
        if not executable:
            return RoleResult(None, {"real_model_request": "NOT_STARTED"}, error="claude CLI not found")
        role_cfg = config["roles"][role]
        settings = claude_cli.build_settings(self.root / "hooks/ownership_hook.py", work,
                                             role_cfg["allowed_paths"], attempt_dir / "hook.log")
        settings_path = attempt_dir / "settings.json"
        settings_path.write_text(json.dumps(settings, indent=2))
        argv = claude_cli.build_argv(executable, role_cfg, settings_path, system_prompt)
        (attempt_dir / "command.json").write_text(json.dumps(argv, indent=2))
        result = run(argv, work, config["limits"]["worker_timeout_seconds"], stdin=prompt,
                     env=claude_cli.environment(), log_dir=attempt_dir)
        (attempt_dir / "process.json").write_text(json.dumps(
            {"exit_code": result.exit_code, "timed_out": result.timed_out, "cancelled": result.cancelled,
             "seconds": round(result.seconds, 1), "reason": result.reason}, indent=2))
        runtime = {"real_model_request": "ATTEMPTED", "seconds": round(result.seconds, 1),
                   "hook_decisions": read_hook_log(attempt_dir / "hook.log")}
        if result.timed_out or result.cancelled:
            return RoleResult(None, runtime, error=f"worker {result.reason}; process group terminated")
        if result.exit_code != 0:
            return RoleResult(None, runtime, error=(f"claude exited {result.exit_code}; see stderr.log. "
                                                    "Authentication, quota and network errors are not coding failures."))
        try:
            envelope = claude_cli.parse_envelope(result.stdout)
            (attempt_dir / "result.json").write_text(json.dumps(envelope, indent=2))
            report, meta = claude_cli.extract_report(envelope)
        except Infrastructure as error:
            return RoleResult(None, runtime, error=str(error))
        except InvalidReport as error:
            runtime["real_model_request"] = "COMPLETED"
            return RoleResult(None, runtime, invalid=str(error))
        runtime.update(meta)
        runtime["real_model_request"] = "COMPLETED"
        return RoleResult(report, runtime)


def read_hook_log(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    decisions = []
    for line in path.read_text().splitlines():
        try:
            decisions.append(json.loads(line))
        except ValueError:
            continue
    return decisions


class ScriptedWorker:
    """Deterministic stand-ins. `behaviours` maps a role to a callable(packet, work) -> report."""

    def __init__(self, behaviours: dict[str, Behaviour]):
        self.behaviours = behaviours
        self.calls: list[str] = []

    def run(self, role: str, packet: dict, prompt: str, system_prompt: str, work: Path,
            attempt_dir: Path, config: dict) -> RoleResult:
        self.calls.append(role)
        behaviour = self.behaviours.get(role)
        if behaviour is None:
            return RoleResult(None, {"real_model_request": "SCRIPTED"}, error=f"no scripted behaviour for {role}")
        try:
            report = behaviour(packet, work)
        except Infrastructure as error:
            return RoleResult(None, {"real_model_request": "SCRIPTED"}, error=str(error))
        if isinstance(report, dict) and "nonce" not in report:
            report = dict(report, nonce=packet["nonce"])
        return RoleResult(report, {"real_model_request": "SCRIPTED", "session_id": f"scripted-{packet['nonce']}"})


def on_first_attempt(first: Behaviour, then: Behaviour) -> Behaviour:
    """A scenario helper: misbehave on a role's first attempt, behave afterwards. Stateless, so it
    works the same whether stages run in one process (`auto`) or one per command (`stage`)."""
    return lambda packet, work: (first if packet["attempt"] == 1 else then)(packet, work)


def load_scripted_module(task_dir: Path):
    path = Path(task_dir) / "scripted.py"
    if not path.is_file():
        raise Infrastructure(f"{path} is missing; the scripted provider needs it")
    spec = importlib.util.spec_from_file_location(f"scripted_{Path(task_dir).name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def scenario_names(task_dir: Path) -> dict[str, str]:
    """Scenario name -> description, from tasks/<task>/scripted.py."""
    module = load_scripted_module(task_dir)
    scenarios = getattr(module, "SCENARIOS", {})
    return {name: spec["description"] for name, spec in scenarios.items()}


def load_scripted(task_dir: Path, scenario: str | None = None) -> ScriptedWorker:
    """Load the task's scripted roles, optionally with one scenario's faulty behaviours applied."""
    module = load_scripted_module(task_dir)
    behaviours = dict(module.BEHAVIOURS)
    if scenario:
        scenarios = getattr(module, "SCENARIOS", {})
        if scenario not in scenarios:
            raise Infrastructure(f"unknown scenario {scenario!r} for {Path(task_dir).name}")
        behaviours.update(scenarios[scenario]["roles"])
    return ScriptedWorker(behaviours)
