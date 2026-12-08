"""Command line. Run with `python3 -B -m four_roles COMMAND`. Nothing to install."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import claude_cli
from .engine import ROOT, Engine, compact, new_run, patch_commands, reset
from .errors import Blocked, Infrastructure
from .profile import ROLES, load_profile, read_json
from .roles import scenario_names
from .verify import probe

CHECK, CROSS = "ok", "FAIL"


def doctor(profile: Path, provider: str | None, task: str | None = None) -> dict:
    config = load_profile(ROOT, profile, provider, task)
    result = {"python": sys.version.split()[0], "profile": str(profile), "provider": config["provider"],
              "task": config["_task_dir"], "sandbox": None, "claude": None, "blocking_issues": []}
    try:
        result["sandbox"] = probe(ROOT / "checks")
    except Infrastructure as error:
        result["sandbox"] = f"BLOCKED: {error}"
        result["blocking_issues"].append(f"sandbox: {error}")
    if config["provider"] == "claude":
        info = claude_cli.inspect()
        result["claude"] = info
        if not info["installed"]:
            result["blocking_issues"].append("claude CLI not found; install Claude Code")
        elif info["error"]:
            result["blocking_issues"].append(info["error"])
        else:
            if not info["logged_in"]:
                result["blocking_issues"].append("claude is not logged in; run `claude auth login`")
            elif config["require_subscription_auth"] and not claude_cli.subscription_auth(info["auth_method"]):
                result["blocking_issues"].append(f"subscription login required, found {info['auth_method']!r}")
            if info["missing_flags"]:
                result["blocking_issues"].append("installed claude lacks flags: " + ", ".join(info["missing_flags"]))
    result["readiness"] = "BLOCKED" if result["blocking_issues"] else "PASSED"
    result["note"] = ("Readiness covers local prerequisites only. No model request was made; a live run is "
                      "the only proof that the CLI, your login and the model all work together.")
    return result


def summary(state: dict) -> dict:
    keys = ("run_id", "status", "next_role", "active_role", "reason", "retryable", "invocations",
            "repair_cycles", "roles", "verified_snapshot", "cost_usd", "approval", "triage")
    return {k: state.get(k) for k in keys}


def marks(verification: dict | None) -> str:
    if not verification:
        return "none yet"
    return "  ".join(f"{name}:{CHECK if c['passed'] else CROSS}" for name, c in verification["checks"].items())


def status_text(engine: Engine, run_id: str) -> str:
    folder, state, config, task = engine.load(run_id)
    if state["status"] == "RUNNING":
        integrity = "not checked while a stage is running"
    else:
        try:
            engine.integrity(folder, state, config)
            integrity = "unchanged"
        except Blocked as error:
            integrity = f"PROBLEM: {error}"
    limits = config["limits"]
    lines = [f"Run {run_id}   task: {task['title']}   provider: {config['provider']}",
             f"Status: {state['status']}   next: {state['next_role'] or '-'}   invocations: "
             f"{state['invocations']}/{limits['max_invocations']}   repair cycles: "
             f"{state['repair_cycles']}/{limits['max_repair_cycles']}   CLI-reported cost: ${state['cost_usd']:.4f}",
             f"Reason: {state['reason']}",
             "Roles:  " + "   ".join(f"{r} {state['roles'][r]}" for r in ROLES),
             f"Verification: {marks(state['verification'])}",
             f"Integrity: {integrity}"]
    if state["history"]:
        lines.append("History:")
        for entry in state["history"]:
            handoff = read_json(folder / entry["handoff"])
            text = (handoff["report"] or {}).get("summary") or handoff["reason"]
            changed = ", ".join(entry["changed_files"]) or "-"
            lines.append(f"  {handoff['invocation']:02d} {entry['role']:<8} #{entry['attempt']} {entry['outcome']:<16} "
                         f"changed: {changed:<28} {text[:90]}")
    if state["status"] == "AWAITING_HUMAN_APPROVAL":
        lines += ["", f"Read the artifacts:  python3 -B -m four_roles show {run_id}",
                  f"Then approve:        python3 -B -m four_roles approve {run_id} --snapshot {state['verified_snapshot']}"]
    elif state["status"] == "BLOCKED" and state["retryable"]:
        what = "reruns only the checks on the kept edits" if state.get("pending_checks") else "runs the role again"
        lines += ["", f"This failure is retryable ({what}):  python3 -B -m four_roles retry {run_id}"]
    return "\n".join(lines)


def show_text(engine: Engine, run_id: str) -> str:
    folder, state, config, task = engine.load(run_id)
    work = folder / "work"
    template = folder / "original"
    from .workspace import unified_diff
    source = state.get("source") or {}
    lines = [f"# Artifacts for run {run_id}: {task['title']}", "",
             f"Original code: {source.get('kind', 'template')} {source.get('path', '')}"
             + (f" at commit {source['commit'][:12]}" if source.get("commit") else ""), "", "## Requirements"]
    lines += [f"- {r}" for r in task["requirements"]]
    lines += ["", "## Diff against the original code", "", unified_diff(template, work) or "(no changes)"]
    qa_folder = config["checks"][config["qa_check"]]["folder"]
    lines += ["", f"## QA tests ({qa_folder}/)"]
    for path in sorted((work / qa_folder).glob("*.py")) if (work / qa_folder).is_dir() else []:
        lines += ["", f"### {path.relative_to(work)}", "", path.read_text()[:20000]]
    lines += ["", "## Observed verification"]
    verification = compact(state["verification"])
    if verification:
        for check in verification["checks"]:
            lines.append(f"- {check['name']} ({check['kind']}): {CHECK if check['passed'] else CROSS}"
                         + (f"  tests on disk {check.get('ast_count')}, counts {check.get('counts')}"
                            if check["kind"] == "unittest" else ""))
            for case in check.get("cases", []):
                lines.append(f"    - {case['name']}: {CHECK if case['passed'] else CROSS}  expected {case.get('expected')!r}")
            if check["name"] == "mutation":
                lines.append(f"    - QA tests fail on the original template: {check.get('qa_tests_fail_on_template')}")
    else:
        lines.append("(none recorded for the current working copy)")
    reviews = [e for e in state["history"] if e["role"] == "REVIEWER" and e["outcome"] in ("PASSED", "FAILED")]
    if reviews:
        report = read_json(folder / reviews[-1]["handoff"])["report"]
        lines += ["", f"## Latest review ({report['outcome']})", "", report["summary"], "", "Findings:"]
        lines += [f"- {f}" for f in report["findings"]] or ["- none"]
        lines += ["", "Evidence:"] + [f"- {e}" for e in report["evidence"]]
    denials, cli_denials, turns, tripped = [], [], [], []
    for entry in state["history"]:
        handoff = read_json(folder / entry["handoff"])
        runtime = handoff["runtime"]
        for decision in runtime.get("hook_decisions", []):
            if decision.get("decision") == "deny":
                denials.append(f"{entry['role']} #{entry['attempt']}: {decision.get('reason')}")
        if runtime.get("permission_denials"):
            cli_denials.append(f"{entry['role']} #{entry['attempt']}: {len(runtime['permission_denials'])} denied tool call(s)")
        if runtime.get("num_turns") is not None:
            turns.append(f"{entry['role']} #{entry['attempt']}: {runtime['num_turns']} turns, "
                         f"{runtime.get('seconds', '?')} s, ${runtime.get('total_cost_usd') or 0:.4f}")
        tripped += [f"{entry['role']} #{entry['attempt']}: {note}" for note in handoff.get("tripwire", [])]
    lines += ["", "## Writes denied by the ownership hook"] + ([f"- {d}" for d in denials] or ["- none"])
    lines += ["", "## Tool calls denied by the CLI"] + ([f"- {d}" for d in cli_denials] or ["- none"])
    lines += ["", "## Constructs worth a second look (heuristic, advisory)"] + ([f"- {t}" for t in tripped] or ["- none"])
    if turns:
        lines += ["", "## Worker sessions"] + [f"- {t}" for t in turns]
    lines += ["", "## Approval", ""]
    if state["status"] == "AWAITING_HUMAN_APPROVAL":
        lines += [f"Verified snapshot: {state['verified_snapshot']}", "",
                  f"    python3 -B -m four_roles approve {run_id} --snapshot {state['verified_snapshot']}"]
    else:
        lines.append(f"Run is {state['status']}; nothing to approve.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -B -m four_roles",
                                     description="Four roles, one orchestrator: a supervised coding exercise")
    commands = parser.add_subparsers(dest="command", required=True)
    doc = commands.add_parser("doctor", help="check local prerequisites; makes no model request")
    doc.add_argument("--profile", type=Path, default=ROOT / "profiles/greeting.json")
    doc.add_argument("--task", help="task directory overriding the profile's task, e.g. tasks/demo-01")
    doc.add_argument("--scripted", action="store_true", help="check for the offline scripted provider")
    doc.add_argument("--strict", action="store_true", help="exit 2 when readiness is BLOCKED")
    doc.add_argument("--json", action="store_true")
    new = commands.add_parser("new", help="create a run: a fresh working copy from the task template")
    new.add_argument("--profile", type=Path, default=ROOT / "profiles/greeting.json")
    new.add_argument("--id")
    new.add_argument("--scripted", action="store_true", help="use the task's scripted roles instead of Claude")
    new.add_argument("--scenario", help="with --scripted: demonstrate one fault scenario (see `scenarios`)")
    new.add_argument("--task", help="task directory overriding the profile's task, e.g. tasks/demo-01")
    scen = commands.add_parser("scenarios", help="list the fault scenarios a task's scripted roles can demonstrate")
    scen.add_argument("--profile", type=Path, default=ROOT / "profiles/greeting.json")
    scen.add_argument("--task", help="task directory overriding the profile's task")
    patch = commands.add_parser("patch", help="write the diff of a verified run as a git-applicable patch")
    patch.add_argument("run_id")
    ui = commands.add_parser("ui", help="local web UI for starting, watching and approving runs")
    ui.add_argument("--host", default="127.0.0.1", help="bind address; keep it on loopback")
    ui.add_argument("--port", type=int, default=8765)
    ui.add_argument("--read-only", action="store_true", help="monitoring only: every action is refused")
    ui.add_argument("--no-browser", action="store_true", help="do not open the page automatically")
    stage = commands.add_parser("stage", help="run the next stage (optionally name it to be explicit)")
    stage.add_argument("run_id")
    stage.add_argument("role", nargs="?", choices=ROLES)
    for name, help_text in (("auto", "run stages until the run stops"), ("show", "print the artifacts to approve against"),
                            ("retry", "resume after a retryable failure")):
        commands.add_parser(name, help=help_text).add_argument("run_id")
    status = commands.add_parser("status", help="one-screen summary with an integrity check")
    status.add_argument("run_id")
    status.add_argument("--json", action="store_true")
    approve = commands.add_parser("approve", help="approve the exact verified snapshot")
    approve.add_argument("run_id")
    approve.add_argument("--snapshot", required=True)
    discard = commands.add_parser("reset", help="delete a run and its working copy")
    discard.add_argument("run_id")
    discard.add_argument("--confirm")
    args = parser.parse_args(argv)
    engine = Engine()
    try:
        if args.command == "doctor":
            result = doctor(args.profile, "scripted" if args.scripted else None, args.task)
            if args.json:
                print(json.dumps(result, indent=2))
            else:
                print(f"Readiness: {result['readiness']}   provider: {result['provider']}   task: {result['task']}")
                print(f"Python {result['python']}   sandbox: {result['sandbox']}")
                if result["claude"]:
                    info = result["claude"]
                    print(f"claude: installed={info['installed']} version={info['version']} logged_in={info['logged_in']} "
                          f"auth={info['auth_method']} missing_flags={info['missing_flags'] or 'none'}")
                for issue in result["blocking_issues"]:
                    print(f"  - {issue}")
                print(result["note"])
            return 2 if args.strict and result["readiness"] == "BLOCKED" else 0
        if args.command == "new":
            run_id = new_run(ROOT, args.profile, args.id, "scripted" if args.scripted else None, args.scenario,
                             args.task)
            print(run_id)
            return 0
        if args.command == "scenarios":
            config = load_profile(ROOT, args.profile, "scripted", args.task)
            names = scenario_names(ROOT / config["_task_dir"])
            for name, description in names.items():
                print(f"{name:<18} {description}")
            if not names:
                print("(this task's scripted roles define no fault scenarios)")
            return 0
        if args.command == "patch":
            path = engine.patch(args.run_id)
            _, state, _, _ = engine.load(args.run_id)
            source = state.get("source") or {}
            print(f"wrote {path}")
            for line in patch_commands(ROOT, source, path):
                print(line)
            return 0
        if args.command == "ui":
            from .ui import serve
            return serve(ROOT, host=args.host, port=args.port, read_only=args.read_only, open_browser=not args.no_browser)
        if args.command == "stage":
            state = engine.stage(args.run_id, args.role)
        elif args.command == "auto":
            def progress(s: dict) -> None:
                last = s["history"][-1] if s["history"] else None
                print(f"[{last['role'] if last else '-'} -> {last['outcome'] if last else '-'}] "
                      f"{s['status']} next={s['next_role'] or '-'}: {s['reason'][:110]}", flush=True)
            state = engine.auto(args.run_id, progress)
        elif args.command == "status":
            if args.json:
                _, state, _, _ = engine.load(args.run_id)
                print(json.dumps(summary(state), indent=2))
                return 0
            print(status_text(engine, args.run_id))
            return 0
        elif args.command == "show":
            print(show_text(engine, args.run_id))
            return 0
        elif args.command == "approve":
            state = engine.approve(args.run_id, args.snapshot)
        elif args.command == "retry":
            state = engine.retry(args.run_id)
        elif args.command == "reset":
            reset(ROOT, args.run_id, args.confirm)
            print(f"deleted run {args.run_id}")
            return 0
        print(status_text(engine, args.run_id))
        return 2 if state["status"] in ("FAILED", "BLOCKED") else 0
    except (Blocked, Infrastructure) as error:
        print(f"{type(error).__name__.upper()}: {error}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("cancelled", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
