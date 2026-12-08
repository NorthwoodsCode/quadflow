"""Bounded subprocess execution: one process group, a timeout, an output cap, streamed logs."""
from __future__ import annotations

import os
import selectors
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Result:
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool = False
    cancelled: bool = False
    seconds: float = 0.0
    reason: str = ""


def run(argv: list[str], cwd: Path | str, timeout: float, *, stdin: str = "",
        env: dict[str, str] | None = None, log_dir: Path | None = None,
        output_cap: int = 16_000_000) -> Result:
    """Run argv in its own session. Kill the whole group on timeout or when output exceeds the cap."""
    files: dict[str, object] = {}
    out = {"stdout": bytearray(), "stderr": bytearray()}
    payload = memoryview(stdin.encode())
    start = time.monotonic()
    timed_out = cancelled = False
    reason = ""
    killed_at: float | None = None
    try:
        if log_dir is not None:
            Path(log_dir).mkdir(parents=True, exist_ok=True)
            for name in out:
                files[name] = open(Path(log_dir) / f"{name}.log", "wb")
        proc = subprocess.Popen(argv, cwd=str(cwd), env=env, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)
    except BaseException:
        for handle in files.values():
            handle.close()
        raise

    def kill_group() -> None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    try:
        with selectors.DefaultSelector() as selector:
            for pipe, name in ((proc.stdout, "stdout"), (proc.stderr, "stderr")):
                os.set_blocking(pipe.fileno(), False)
                selector.register(pipe, selectors.EVENT_READ, name)
            os.set_blocking(proc.stdin.fileno(), False)
            if payload:
                selector.register(proc.stdin, selectors.EVENT_WRITE, "stdin")
            else:
                proc.stdin.close()
            while selector.get_map() or proc.poll() is None:
                now = time.monotonic()
                if not timed_out and now - start > timeout:
                    timed_out, reason = True, f"timeout after {timeout}s"
                if (timed_out or cancelled) and killed_at is None:
                    kill_group()
                    killed_at = now
                for key, _ in selector.select(0.1):
                    if key.data == "stdin":
                        try:
                            written = os.write(key.fd, payload[:65536])
                            payload = payload[written:]
                        except BrokenPipeError:
                            payload = memoryview(b"")
                        except BlockingIOError:
                            continue
                        if not payload:
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                        continue
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        key.fileobj.close()
                        continue
                    out[key.data].extend(chunk)
                    if key.data in files:
                        files[key.data].write(chunk)
                        files[key.data].flush()
                    if not cancelled and sum(map(len, out.values())) > output_cap:
                        cancelled, reason = True, f"output exceeded {output_cap} bytes"
                if killed_at is not None and time.monotonic() - killed_at > 3:
                    break
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
    finally:
        # The child may have exited before its own children did. Terminate the whole group.
        kill_group()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            pass
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            try:
                pipe.close()
            except OSError:
                pass
        for handle in files.values():
            handle.close()
    return Result(proc.returncode, out["stdout"].decode(errors="replace"),
                  out["stderr"].decode(errors="replace"), timed_out, cancelled,
                  time.monotonic() - start, reason)
