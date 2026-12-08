"""Local web UI for human input and monitoring: a thin controller over the run directories.

Reads are plain file reads and never take a run lock, so the page can watch a stage while it runs.
Long actions (`auto`, `stage`) run as the command-line tool in a subprocess, so lock discipline and
interrupt handling are exactly the CLI's and the UI process is never the one holding a run. Short
actions (new, approve, retry, patch, reset) call the engine, which takes the lock briefly. Every API
request needs the token printed at startup; mutating requests also need a loopback Origin, and
`--read-only` refuses them outright. The orchestrator stays the only writer of run state.
"""
from __future__ import annotations

import collections
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .engine import (OWNER, PACKAGE_PARENT, ROOT, RUN_ID, Engine, compact, new_run, patch_commands, reset,
                     run_path, runs_dir)
from .errors import Blocked, Infrastructure
from .profile import ROLES, load_profile, read_json
from .roles import scenario_names
from .workspace import relative_within, unified_diff

STATIC = Path(__file__).parent / "ui_static"
MAX_FILE_BYTES = 2_000_000
ATTEMPT_NAME = re.compile(r"\d{2}-(SCOUT|BUILDER|QA|REVIEWER)-\d+(-r\d+)?")
READABLE_PREFIXES = ("attempts/", "work/", "original/")
READABLE_FILES = ("state.json", "config.json", "initial.json", "candidate.patch", "approved.patch")
LIVE_CONFIRMATION = "spend"
LIVE_COST_NOTE = ("A live run spends your Claude subscription usage: one session per role, four on the happy path, "
                  "more with repairs. The one live Scout so far cost about $0.29 at list price on the default model.")


class Job:
    """One subprocess running `python3 -B -m four_roles auto|stage RUN_ID` for a run."""

    def __init__(self, kind: str, process: subprocess.Popen):
        self.kind, self.process = kind, process
        self.started = time.time()
        self.lines: collections.deque[str] = collections.deque(maxlen=400)
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        for line in self.process.stdout:
            self.lines.append(line.rstrip("\n"))
        self.process.wait()

    def running(self) -> bool:
        return self.process.poll() is None

    def describe(self) -> dict:
        return {"kind": self.kind, "pid": self.process.pid, "running": self.running(),
                "exit_code": self.process.poll(), "seconds": round(time.time() - self.started, 1),
                "lines": list(self.lines)[-30:]}


class UIApp:
    def __init__(self, root: Path = ROOT, read_only: bool = False, token: str | None = None,
                 python: str = sys.executable):
        self.root = Path(root)
        self.read_only = read_only
        self.token = token or secrets.token_urlsafe(24)
        self.python = python
        self.engine = Engine(self.root)
        self.jobs: dict[str, Job] = {}
        self.guard = threading.Lock()

    # ----- reads ----------------------------------------------------------------------------

    def overview(self) -> dict:
        profiles = sorted(p.name for p in (self.root / "profiles").glob("*.json"))
        profile_tasks = {}
        for name in profiles:
            try:
                profile_tasks[name] = read_json(self.root / "profiles" / name).get("task")
            except (Blocked, AttributeError):
                profile_tasks[name] = None
        tasks = []
        for folder in sorted(self.root.glob("tasks/*")):
            if not (folder / "task.json").is_file():
                continue
            task = read_json(folder / "task.json")
            scenarios = scenario_names(folder) if (folder / "scripted.py").is_file() else {}
            tasks.append({"dir": f"tasks/{folder.name}", "title": task.get("title", folder.name),
                          "scripted": (folder / "scripted.py").is_file(), "scenarios": scenarios,
                          "source": task.get("source"), "notes": task.get("notes_for_humans", "")})
        tickets = []
        for path in sorted(self.root.glob("demo/tickets/*.md")):
            number = path.name.split("-", 1)[0]
            title = next((line.lstrip("# ").strip() for line in path.read_text().splitlines() if line.startswith("#")), path.stem)
            contract = f"tasks/demo-{number}"
            tickets.append({"file": f"demo/tickets/{path.name}", "title": title, "contract": contract,
                            "has_contract": (self.root / contract / "task.json").is_file(),
                            "text": path.read_text()[:4000]})
        return {"root": str(self.root), "runs_dir": str(runs_dir(self.root)), "read_only": self.read_only,
                "profiles": profiles, "profile_tasks": profile_tasks, "tasks": tasks, "tickets": tickets, "roles": list(ROLES),
                "live_cost_note": LIVE_COST_NOTE, "live_confirmation": LIVE_CONFIRMATION}

    def runs(self) -> list[dict]:
        rows = []
        for folder in sorted(runs_dir(self.root).iterdir()):
            if not (folder / "state.json").is_file() or not (folder / "owner.json").is_file():
                continue
            try:
                if read_json(folder / "owner.json").get("tool") != OWNER:
                    continue
                state, config = read_json(folder / "state.json"), read_json(folder / "config.json")
                task = read_json(self.root / config["_task_dir"] / "task.json")
            except (Blocked, OSError, KeyError, TypeError):
                continue
            job = self.jobs.get(folder.name)
            rows.append({"run_id": folder.name, "status": state["status"], "next_role": state["next_role"],
                         "task": task.get("title"), "task_dir": config["_task_dir"], "provider": config["provider"],
                         "scenario": config.get("scenario"), "invocations": state["invocations"],
                         "repair_cycles": state["repair_cycles"], "cost_usd": state.get("cost_usd", 0.0),
                         "retryable": state.get("retryable", False), "created": state.get("created"),
                         "job": job.describe() if job else None})
        rows.sort(key=lambda r: r.get("created") or "", reverse=True)
        return rows

    def run(self, run_id: str) -> dict:
        folder, state, config, task = self.engine.load(run_id)
        job = self.jobs.get(run_id)
        if state["status"] == "RUNNING" or (job and job.running()):
            integrity = "not checked while a stage is running"
        else:
            try:
                self.engine.integrity(folder, state, config)
                integrity = "unchanged"
            except Blocked as error:
                integrity = f"PROBLEM: {error}"
        history = []
        for entry in state["history"]:
            handoff = read_json(folder / entry["handoff"])
            report = handoff.get("report") or {}
            runtime = handoff.get("runtime") or {}
            history.append({**entry, "attempt_dir": str(Path(entry["handoff"]).parent),
                            "summary": report.get("summary") or handoff.get("reason"),
                            "report_outcome": report.get("outcome"), "repair_target": report.get("repair_target"),
                            "findings": report.get("findings", []), "evidence": report.get("evidence", []),
                            "scope_violations": handoff.get("scope_violations", []),
                            "notes": handoff.get("notes", []), "tripwire": handoff.get("tripwire", []),
                            "verification": compact(handoff.get("verification")),
                            "runtime": {k: runtime.get(k) for k in ("real_model_request", "num_turns", "seconds",
                                                                     "total_cost_usd", "structured_output_source", "models")},
                            "hook_denials": [d for d in runtime.get("hook_decisions", []) if d.get("decision") == "deny"],
                            "permission_denials": len(runtime.get("permission_denials") or [])})
        limits = config["limits"]
        patches = [n for n in ("approved.patch", "candidate.patch") if (folder / n).is_file()]
        stranded = state["status"] == "RUNNING" and not (job and job.running())
        return {"run_id": run_id, "stranded": stranded, "state": {k: state.get(k) for k in (
                    "status", "next_role", "active_role", "reason", "retryable", "pending_checks", "invocations",
                    "repair_cycles", "attempts", "roles", "verified_snapshot", "approval", "cost_usd", "created",
                    "triage", "source", "latest_attempt")},
                "limits": limits, "provider": config["provider"], "scenario": config.get("scenario"),
                "task_dir": config["_task_dir"], "task": {k: task.get(k) for k in ("title", "requirements", "acceptance_cases",
                                                                                   "expected_initial_failures", "notes_for_humans")},
                "roles": {r: {"tools": config["roles"][r]["tools"], "allowed_paths": config["roles"][r]["allowed_paths"]} for r in ROLES},
                "checks": config["checks"], "stage_checks": config["stage_checks"],
                "verification": compact(state["verification"]), "initial_validation": state.get("initial_validation"),
                "integrity": integrity, "history": history, "patches": patches,
                "job": job.describe() if job else None}

    def attempt(self, run_id: str, name: str) -> dict:
        if not ATTEMPT_NAME.fullmatch(name):
            raise ValueError("not an attempt directory name")
        folder = run_path(self.root, run_id) / "attempts" / name
        if not folder.is_dir():
            raise FileNotFoundError(name)
        files = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file() and "before/" not in p.relative_to(folder).as_posix())
        out = {"name": name, "files": [{"path": f, "bytes": (folder / f).stat().st_size} for f in files]}
        for key in ("packet", "report", "handoff"):
            path = folder / f"{key}.json"
            out[key] = read_json(path) if path.is_file() else None
        if out["handoff"]:
            out["handoff"]["verification"] = compact(out["handoff"].get("verification"))
        return out

    def file(self, run_id: str, raw: str) -> dict:
        folder = run_path(self.root, run_id)
        try:
            rel = relative_within(folder, raw)
        except Blocked as error:
            raise ValueError(str(error)) from None
        if not (rel in READABLE_FILES or rel.startswith(READABLE_PREFIXES)):
            raise ValueError("that file is not readable through the UI")
        path = folder / rel
        if path.is_symlink() or not path.is_file():
            raise FileNotFoundError(rel)
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ValueError(f"file is {size} bytes; the UI shows up to {MAX_FILE_BYTES}")
        return {"path": rel, "bytes": size, "text": path.read_text(errors="replace")}

    def diff(self, run_id: str) -> dict:
        folder = run_path(self.root, run_id)
        return {"diff": unified_diff(folder / "original", folder / "work")}

    def qa_tests(self, run_id: str) -> dict:
        folder, state, config, _ = self.engine.load(run_id)
        qa = config["checks"][config["qa_check"]]
        files = []
        if qa["kind"] == "unittest" and (folder / "work" / qa["folder"]).is_dir():
            for path in sorted((folder / "work" / qa["folder"]).glob("*.py")):
                files.append({"path": f"{qa['folder']}/{path.name}", "text": path.read_text(errors="replace")[:MAX_FILE_BYTES]})
        return {"folder": qa.get("folder"), "files": files}

    # ----- actions --------------------------------------------------------------------------

    def create(self, body: dict) -> dict:
        profile = str(body.get("profile") or "greeting.json")
        if "/" in profile or not profile.endswith(".json"):
            raise ValueError("profile must be a file name from profiles/")
        scripted = bool(body.get("scripted", True))
        if not scripted and body.get("confirm_live") != LIVE_CONFIRMATION:
            raise Blocked(f"A live run spends your subscription usage. Type {LIVE_CONFIRMATION!r} to confirm.")
        run_id = new_run(self.root, self.root / "profiles" / profile, body.get("run_id") or None,
                         "scripted" if scripted else None, body.get("scenario") or None, body.get("task") or None)
        return {"run_id": run_id}

    def start(self, run_id: str, kind: str) -> dict:
        if kind not in ("auto", "stage"):
            raise ValueError("kind must be auto or stage")
        run_path(self.root, run_id)
        with self.guard:
            job = self.jobs.get(run_id)
            if job and job.running():
                raise Blocked("an orchestrator job is already running for this run")
            env = dict(os.environ, FOUR_ROLES_ROOT=str(self.root), PYTHONUNBUFFERED="1")
            process = subprocess.Popen([self.python, "-B", "-m", "four_roles", kind, run_id], cwd=PACKAGE_PARENT,
                                       env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT, text=True, start_new_session=True)
            self.jobs[run_id] = Job(kind, process)
            return self.jobs[run_id].describe()

    def cancel(self, run_id: str) -> dict:
        job = self.jobs.get(run_id)
        if not job or not job.running():
            raise Blocked("no orchestrator job is running for this run")
        os.killpg(os.getpgid(job.process.pid), signal.SIGINT)  # the engine reverts the attempt and blocks, retryable
        return job.describe()

    def approve(self, run_id: str, snapshot: str) -> dict:
        if not isinstance(snapshot, str) or not re.fullmatch(r"[0-9a-f]{64}", snapshot):
            raise Blocked("paste the 64-character verified snapshot hash exactly; nothing changed")
        return {"status": self.engine.approve(run_id, snapshot)["status"]}

    def retry(self, run_id: str) -> dict:
        return {"status": self.engine.retry(run_id)["status"]}

    def patch(self, run_id: str) -> dict:
        path = self.engine.patch(run_id)
        _, state, _, _ = self.engine.load(run_id)
        return {"path": str(path), "commands": patch_commands(self.root, state.get("source") or {}, path)}

    def reset(self, run_id: str, confirm: str) -> dict:
        job = self.jobs.get(run_id)
        if job and job.running():
            raise Blocked("cancel the running job first")
        reset(self.root, run_id, confirm)
        self.jobs.pop(run_id, None)
        return {"deleted": run_id}

    def doctor(self, body: dict) -> dict:
        from . import __main__ as cli
        profile = str(body.get("profile") or "greeting.json")
        if "/" in profile:
            raise ValueError("profile must be a file name from profiles/")
        return cli.doctor(self.root / "profiles" / profile, "scripted" if body.get("scripted", True) else None,
                          body.get("task") or None)


class Handler(BaseHTTPRequestHandler):
    app: UIApp = None  # set per server

    def log_message(self, format, *args):  # noqa: A002 - keep the console for the startup line
        pass

    # ----- plumbing ----
    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: object) -> None:
        self._send(status, json.dumps(payload, indent=1).encode(), "application/json; charset=utf-8")

    def _authorized(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-Four-Roles-Token", ""), self.app.token)

    def _loopback_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        host = urlparse(origin).hostname
        return host in ("127.0.0.1", "localhost", "::1")

    def _host_ok(self) -> bool:
        """The Host header must name this loopback server: a DNS-rebinding page cannot satisfy that."""
        host = self.headers.get("Host", "")
        name = host.rsplit(":", 1)[0] if host.count(":") == 1 else host
        return name.strip("[]") in ("127.0.0.1", "localhost", "::1")

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 100_000:
            raise ValueError("request too large")
        data = json.loads(self.rfile.read(length) or b"{}")
        if not isinstance(data, dict):
            raise ValueError("body must be a JSON object")
        return data

    def _handle(self, method: str) -> None:
        url = urlparse(self.path)
        parts = [p for p in url.path.split("/") if p]
        try:
            if not self._host_ok():
                return self._json(HTTPStatus.MISDIRECTED_REQUEST, {"error": "unexpected Host header"})
            if method == "GET" and not parts:
                return self._send(HTTPStatus.OK, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
            if method == "GET" and parts in (["app.js"], ["style.css"]):
                kind = "application/javascript" if parts[0].endswith(".js") else "text/css"
                return self._send(HTTPStatus.OK, (STATIC / parts[0]).read_bytes(), f"{kind}; charset=utf-8")
            if not parts or parts[0] != "api":
                return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            if not self._authorized():
                return self._json(HTTPStatus.UNAUTHORIZED, {"error": "missing or wrong token; open the URL the ui command printed"})
            if method == "POST":
                if self.app.read_only:
                    return self._json(HTTPStatus.FORBIDDEN, {"error": "this UI is read-only"})
                if not self._loopback_origin():
                    return self._json(HTTPStatus.FORBIDDEN, {"error": "requests must come from this machine"})
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    return self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "POST bodies must be application/json"})
            return self._route(method, parts[1:], parse_qs(url.query))
        except Blocked as error:
            self._json(HTTPStatus.CONFLICT, {"error": str(error)})
        except Infrastructure as error:
            self._json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": str(error)})
        except FileNotFoundError as error:
            self._json(HTTPStatus.NOT_FOUND, {"error": f"not found: {error}"})
        except (ValueError, KeyError, TypeError) as error:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(error) or type(error).__name__})
        except OSError as error:
            self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)})

    def _route(self, method: str, parts: list[str], query: dict) -> None:
        app = self.app
        if method == "GET":
            if parts == ["overview"]:
                return self._json(HTTPStatus.OK, app.overview())
            if parts == ["runs"]:
                return self._json(HTTPStatus.OK, app.runs())
            if len(parts) >= 2 and parts[0] == "runs":
                run_id = parts[1]
                if not RUN_ID.fullmatch(run_id):
                    raise ValueError("bad run id")
                rest = parts[2:]
                if not rest:
                    return self._json(HTTPStatus.OK, app.run(run_id))
                if rest == ["diff"]:
                    return self._json(HTTPStatus.OK, app.diff(run_id))
                if rest == ["qa-tests"]:
                    return self._json(HTTPStatus.OK, app.qa_tests(run_id))
                if rest == ["file"]:
                    return self._json(HTTPStatus.OK, app.file(run_id, (query.get("path") or [""])[0]))
                if len(rest) == 2 and rest[0] == "attempts":
                    return self._json(HTTPStatus.OK, app.attempt(run_id, rest[1]))
            return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        if method == "POST":
            if parts == ["runs"]:
                return self._json(HTTPStatus.CREATED, app.create(self._body()))
            if parts == ["doctor"]:
                return self._json(HTTPStatus.OK, app.doctor(self._body()))
            if len(parts) == 3 and parts[0] == "runs":
                run_id, action = parts[1], parts[2]
                if not RUN_ID.fullmatch(run_id):
                    raise ValueError("bad run id")
                body = self._body()
                if action in ("auto", "stage"):
                    return self._json(HTTPStatus.ACCEPTED, app.start(run_id, action))
                if action == "cancel":
                    return self._json(HTTPStatus.OK, app.cancel(run_id))
                if action == "approve":
                    return self._json(HTTPStatus.OK, app.approve(run_id, body.get("snapshot", "")))
                if action == "retry":
                    return self._json(HTTPStatus.OK, app.retry(run_id))
                if action == "patch":
                    return self._json(HTTPStatus.OK, app.patch(run_id))
                if action == "reset":
                    return self._json(HTTPStatus.OK, app.reset(run_id, str(body.get("confirm", ""))))
            return self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
        return self._json(HTTPStatus.METHOD_NOT_ALLOWED, {"error": "method not allowed"})

    def do_GET(self):  # noqa: N802 - http.server API
        self._handle("GET")

    def do_POST(self):  # noqa: N802
        self._handle("POST")


def make_server(app: UIApp, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def url_for(server: ThreadingHTTPServer, token: str) -> str:
    host, port = server.server_address[:2]
    return f"http://{host}:{port}/?token={token}"


def serve(root: Path, host: str = "127.0.0.1", port: int = 8765, read_only: bool = False,
          open_browser: bool = True) -> int:
    if host not in ("127.0.0.1", "localhost", "::1"):
        print("refusing to bind off loopback: the UI has no authentication beyond its token", file=sys.stderr)
        return 2
    app = UIApp(root, read_only=read_only)
    server = make_server(app, host, port)
    url = url_for(server, app.token)
    print(f"four roles UI: {url}", flush=True)
    print("read-only: actions are refused" if read_only else
          "actions enabled for this browser session; Ctrl+C stops the UI, not any running stage", flush=True)
    if open_browser:
        threading.Thread(target=lambda: webbrowser.open(url), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    running = [run_id for run_id, job in app.jobs.items() if job.running()]
    if running:
        print(f"orchestrator jobs still running for: {', '.join(running)} (they finish on their own)")
    return 0
