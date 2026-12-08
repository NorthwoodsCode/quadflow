"""Scripted roles for contracts that ship a reference solution.

Builder and QA copy the files of `tasks/<task>/solution/` that fall within their allowed paths,
honouring an optional `solution/DELETE` list of paths to remove. Scout and Reviewer report from the
contract. That makes every ticket runnable offline, and lets the tests prove each contract is
satisfiable before a model ever sees it.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from .workspace import matches


def report(summary: str, findings=(), evidence=(), outcome: str = "PASSED", repair_target: str = "NONE",
           changed=(), blocking=()) -> dict:
    return {"outcome": outcome, "summary": summary, "findings": list(findings), "evidence": list(evidence),
            "repair_target": repair_target, "blocking_issues": list(blocking), "changed_files": list(changed)}


def apply_solution(solution: Path, work: Path, allowed: list[str]) -> list[str]:
    """Copy the solution files a role owns into the working copy; return the paths it changed."""
    changed: list[str] = []
    for path in sorted(p for p in solution.rglob("*") if p.is_file()):
        rel = path.relative_to(solution).as_posix()
        if rel == "DELETE" or "__pycache__" in rel:
            continue
        if matches(rel, allowed):
            target = work / rel
            if target.is_file() and target.read_bytes() == path.read_bytes():
                continue  # already in place: report only what actually changes
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            changed.append(rel)
    delete = solution / "DELETE"
    if delete.is_file():
        for rel in delete.read_text().split():
            if matches(rel, allowed) and (work / rel).exists():
                (work / rel).unlink()
                changed.append(rel)
    return changed


def solution_behaviours(task_dir: Path) -> dict:
    task_dir = Path(task_dir)
    task = json.loads((task_dir / "task.json").read_text())
    solution = task_dir / "solution"

    def scout(packet: dict, work: Path) -> dict:
        return report(f"Investigated: {task['title']}.", [f"requirement: {r}" for r in task["requirements"]],
                      ["Read the task contract", "Read the modules the ticket names", "Read the baseline tests"])

    def builder(packet: dict, work: Path) -> dict:
        changed = apply_solution(solution, work, packet["allowed_paths"])
        return report("Applied the smallest change that satisfies the contract.",
                      evidence=[f"Edited {path}" for path in changed], changed=changed)

    def qa(packet: dict, work: Path) -> dict:
        changed = apply_solution(solution, work, packet["allowed_paths"])
        return report("Pinned every acceptance case as a unit test.",
                      evidence=[f"Wrote {path}" for path in changed], changed=changed)

    def reviewer(packet: dict, work: Path) -> dict:
        if packet.get("triage_required"):
            return report("The QA tests disagree with the application; the tests are wrong.",
                          ["QA tests encode a different expectation than the contract"], ["Read the diff and the tests"],
                          outcome="FAILED", repair_target="QA")
        return report("The diff meets every requirement; the QA tests pin the contract; checks passed.",
                      evidence=["Diff against the original", "QA tests", "Observed verification"])

    return {"SCOUT": scout, "BUILDER": builder, "QA": qa, "REVIEWER": reviewer}
