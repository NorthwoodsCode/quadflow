#!/usr/bin/env python3
"""PreToolUse hook: deny file-writing tools outside the role's allowed paths.

The orchestrator passes this hook to every Claude Code worker through --settings. It is
defense in depth: the orchestrator also diffs the working copy after the worker finishes and
reverts anything out of scope. The hook just stops the write earlier and tells the model why.

Usage: python3 -I ownership_hook.py --work DIR [--allow PATTERN ...] [--log FILE]
Reads the hook payload (JSON) on stdin. Exit 0 allows the tool call. Exit 2 denies it and
the text on stderr is shown to the model. Malformed input is denied: the hook fails closed.
This file is intentionally self-contained so it runs under `python3 -I` with no package path.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import os
import sys
from pathlib import Path

WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def matches(path: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if path == pattern or fnmatch.fnmatchcase(path, pattern):
            return True
        if pattern.endswith("/*") and path == pattern[:-2]:
            return True
    return False


def log(path: str | None, record: dict) -> None:
    """Best effort: a log failure must never change the decision."""
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
    except OSError:
        pass


def decide(payload: dict, work: str, allow: list[str]) -> tuple[bool, str, str]:
    """Return (allowed, relative path or '', reason)."""
    tool = payload.get("tool_name")
    if not isinstance(tool, str):
        return False, "", "hook payload has no tool_name"
    if tool not in WRITE_TOOLS:
        return True, "", "not a file-writing tool"
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return False, "", f"{tool} call whose tool_input is not an object"
    raw = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(raw, str) or not raw:
        return False, "", f"{tool} call without a file path"
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else work
    candidate = Path(raw) if os.path.isabs(raw) else Path(cwd) / raw
    if os.path.islink(candidate):
        return False, raw, f"{tool} on a symlink is not allowed"
    real_root = os.path.realpath(work)
    target = os.path.join(os.path.realpath(candidate.parent), candidate.name)
    rel = os.path.relpath(target, real_root)
    if rel.startswith("..") or os.path.isabs(rel):
        return False, raw, f"{tool} to {raw} is outside the working copy"
    rel = Path(rel).as_posix()
    if not matches(rel, allow):
        return False, rel, (f"{tool} to {rel} is outside this role's allowed paths "
                            f"{allow or '[none: this role is read-only]'}; the change would be reverted")
    return True, rel, "within allowed paths"


def main() -> int:
    try:
        return _main()
    except BaseException as error:  # noqa: BLE001 - any failure of the hook itself denies the write
        try:
            print(f"ownership hook: internal error ({type(error).__name__}: {error}); denying", file=sys.stderr)
        except Exception:
            pass
        return 2


def _main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work", required=True)
    parser.add_argument("--allow", action="append", default=[])
    parser.add_argument("--log")
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("payload is not an object")
    except ValueError as error:
        log(args.log, {"decision": "deny", "reason": f"unreadable payload: {error}"})
        print(f"ownership hook: unreadable payload ({error}); denying", file=sys.stderr)
        return 2
    allowed, rel, reason = decide(payload, args.work, args.allow)
    log(args.log, {"tool": payload.get("tool_name"), "path": rel,
                   "decision": "allow" if allowed else "deny", "reason": reason})
    if not allowed:
        print(f"ownership hook: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
