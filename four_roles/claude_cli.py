"""The one provider adapter: build a `claude -p` command for a role and read what comes back.

Nothing here makes a model request on its own. `inspect` only runs version, auth-status and
help commands. The engine calls `build_argv` once per role and parses the result envelope.
"""
from __future__ import annotations

import json
import os
import shlex
import shutil
import sys
from pathlib import Path

from .errors import Infrastructure, InvalidReport
from .process import run

READ_TOOLS = ("Read", "Grep", "Glob")
WRITE_TOOLS = ("Edit", "Write")
PERMITTED_TOOLS = READ_TOOLS + WRITE_TOOLS
# Every flag the adapter passes. `doctor` and preflight check each one against `claude --help`.
REQUIRED_FLAGS = ("--print", "--output-format", "--json-schema", "--tools", "--allowedTools",
                  "--disallowedTools", "--permission-mode", "--permission-prompts", "--restricted",
                  "--strict-mcp-config", "--mcp-config", "--no-session-persistence", "--settings",
                  "--append-system-prompt", "--disable-slash-commands", "--model", "--effort")
DENIED_TOOLS = ("Bash", "WebFetch", "WebSearch", "Agent", "Task", "NotebookEdit", "KillShell",
                "BashOutput", "TodoWrite")
SUBSCRIPTION_METHODS = ("claude.ai", "oauth", "oauth_token", "subscription")

REPORT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "nonce": {"type": "string"},
        "outcome": {"type": "string", "enum": ["PASSED", "FAILED", "BLOCKED"]},
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "evidence": {"type": "array", "items": {"type": "string"}},
        "repair_target": {"type": "string", "enum": ["NONE", "BUILDER", "QA"]},
        "blocking_issues": {"type": "array", "items": {"type": "string"}},
        "changed_files": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["nonce", "outcome", "summary", "findings", "evidence", "repair_target",
                 "blocking_issues", "changed_files"],
}


def environment() -> dict[str, str]:
    """Pass login, locale and proxy settings through; strip API keys and the nesting marker.

    API-key variables are removed so the CLI uses the saved subscription login. CLAUDECODE is
    removed because the worker is a new session, not a nested one."""
    keep = ("PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TERM", "SHELL", "TMPDIR",
            "CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
            "XDG_RUNTIME_DIR", "SSL_CERT_FILE", "SSL_CERT_DIR", "HTTP_PROXY", "HTTPS_PROXY",
            "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy")
    return {key: value for key, value in os.environ.items() if key in keep}


def build_settings(hook: Path, work: Path, allowed: list[str], log: Path) -> dict:
    """Settings passed with --settings: a PreToolUse hook that denies writes outside `allowed`."""
    command = [sys.executable, "-I", str(hook), "--work", str(work), "--log", str(log)]
    for pattern in allowed:
        command += ["--allow", pattern]
    # The CLI runs hook commands through a shell. Quote every part, or a pattern like tests_qa/* is
    # expanded against the working copy before the hook ever sees it.
    quoted = " ".join(shlex.quote(part) for part in command)
    return {"hooks": {"PreToolUse": [{"matcher": "Edit|Write|MultiEdit|NotebookEdit",
                                      "hooks": [{"type": "command", "command": quoted, "timeout": 15}]}]}}


def build_argv(executable: str, role_cfg: dict, settings_path: Path, system_prompt: str) -> list[str]:
    tools = list(role_cfg["tools"])
    writes = any(tool in WRITE_TOOLS for tool in tools)
    argv = [executable, "--print", "--output-format", "json", "--json-schema", json.dumps(REPORT_SCHEMA),
            "--tools", ",".join(tools), "--disallowedTools", *DENIED_TOOLS,
            "--permission-mode", "acceptEdits" if writes else "dontAsk",
            "--permission-prompts", "none", "--restricted", "--strict-mcp-config",
            "--mcp-config", '{"mcpServers":{}}', "--no-session-persistence",
            "--settings", str(settings_path), "--append-system-prompt", system_prompt,
            "--disable-slash-commands"]
    # Pre-approve exactly the tools the role has, so no permission prompt can ever be pending.
    argv += ["--allowedTools", *tools]
    if role_cfg.get("model"):
        argv += ["--model", role_cfg["model"]]
    if role_cfg.get("effort"):
        argv += ["--effort", role_cfg["effort"]]
    return argv


def parse_envelope(stdout: str) -> dict:
    """Accept the single result object, an array of messages, or JSON lines; return the result."""
    text = stdout.strip()
    if not text:
        raise Infrastructure("claude produced no output")
    try:
        data = json.loads(text)
    except ValueError:
        events = []
        for line in text.splitlines():
            line = line.strip()
            if line:
                try:
                    events.append(json.loads(line))
                except ValueError:
                    continue
        data = events
    if isinstance(data, dict):
        candidates = [data]
    elif isinstance(data, list):
        candidates = [e for e in data if isinstance(e, dict)]
    else:
        raise Infrastructure("claude output is neither an object nor a list")
    results = [e for e in candidates if e.get("type") == "result"]
    if not results:
        raise Infrastructure("claude output has no result message; inspect stdout.log")
    return results[-1]


def extract_report(result: dict) -> tuple[dict, dict]:
    """Return (report, runtime metadata) from a result envelope, or raise."""
    if result.get("is_error") or result.get("subtype") not in (None, "success"):
        raise Infrastructure(f"claude reported {result.get('subtype') or 'an error'}: "
                             f"{str(result.get('result') or '')[:500]}")
    runtime = {"session_id": result.get("session_id"), "num_turns": result.get("num_turns"),
               "duration_ms": result.get("duration_ms"), "total_cost_usd": result.get("total_cost_usd"),
               "usage": result.get("usage"), "models": sorted((result.get("modelUsage") or {}).keys()),
               "permission_denials": result.get("permission_denials") or [],
               "structured_output_source": None}
    report = result.get("structured_output")
    if isinstance(report, dict):
        runtime["structured_output_source"] = "structured_output"
        return report, runtime
    text = result.get("result")
    if isinstance(text, str):
        stripped = text.strip()
        if stripped.startswith("```"):
            stripped = stripped.strip("`")
            stripped = stripped[4:] if stripped.startswith("json") else stripped
        try:
            parsed = json.loads(stripped)
        except ValueError:
            parsed = None
        if isinstance(parsed, dict):
            runtime["structured_output_source"] = "result_text"
            return parsed, runtime
    raise InvalidReport("claude finished without a structured report")


def validate_report(report: object, nonce: str) -> dict:
    """Stdlib validation of the report shape; the CLI's schema enforcement is not assumed."""
    schema = REPORT_SCHEMA["properties"]
    if not isinstance(report, dict) or set(report) != set(schema):
        raise InvalidReport("report has missing or unexpected fields")
    for key, spec in schema.items():
        value = report[key]
        if spec["type"] == "string":
            if not isinstance(value, str) or ("enum" in spec and value not in spec["enum"]):
                raise InvalidReport(f"report field {key} is invalid")
        elif not isinstance(value, list) or any(not isinstance(v, str) for v in value):
            raise InvalidReport(f"report field {key} must be a list of strings")
    if report["nonce"] != nonce:
        raise InvalidReport("report nonce does not match this attempt")
    if not report["summary"].strip():
        raise InvalidReport("report summary is empty")
    if report["outcome"] == "BLOCKED" and not report["blocking_issues"]:
        raise InvalidReport("BLOCKED report without blocking_issues")
    if report["outcome"] == "PASSED" and report["blocking_issues"]:
        raise InvalidReport("PASSED report with blocking_issues")
    return report


def inspect(executable: str | None = None) -> dict:
    """Installed, logged in, and required flags present: three facts, no model request."""
    path = executable or shutil.which("claude")
    info = {"installed": bool(path), "path": path, "version": None, "logged_in": None,
            "auth_method": None, "missing_flags": list(REQUIRED_FLAGS), "error": None}
    if not path:
        info["error"] = "claude CLI not found on PATH"
        return info
    try:
        version = run([path, "--version"], Path.cwd(), 20, env=environment())
        info["version"] = version.stdout.strip() or version.stderr.strip()
        auth = run([path, "auth", "status"], Path.cwd(), 30, env=environment())
        try:
            data = json.loads(auth.stdout)
            info["logged_in"] = auth.exit_code == 0 and data.get("loggedIn") is True
            info["auth_method"] = data.get("authMethod")
        except (ValueError, AttributeError):
            info["logged_in"] = False
            info["auth_method"] = "unknown (auth status was not JSON)"
        help_text = run([path, "--help"], Path.cwd(), 20, env=environment()).stdout
        info["missing_flags"] = [flag for flag in REQUIRED_FLAGS if flag not in help_text]
    except OSError as error:
        info["error"] = f"could not run claude: {error}"
    return info


def subscription_auth(auth_method: object) -> bool:
    return isinstance(auth_method, str) and any(m in auth_method.lower() for m in SUBSCRIPTION_METHODS)
