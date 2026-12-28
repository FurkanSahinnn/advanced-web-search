"""One CLI child process that talks JSON lines, and the registry to end them all."""

from __future__ import annotations

import asyncio
import atexit
import json
import logging
import os
import signal
import subprocess
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import psutil

from ..errors import LLMError
from ..model_ids import CLI_LABELS
from .base import Timeouts, exit_failure, failure
from .env import child_env, scratch

log = logging.getLogger("advanced_web_search.agent_cli")

LINE_LIMIT = 16 * 1024 * 1024
_STDERR_TAIL = 8 * 1024
_EXIT_GRACE = 0.5  # to end by itself once stdin is closed

# Everything spawn() started and that was not waited for yet.
_live: set[asyncio.subprocess.Process] = set()


def _platform_options() -> dict[str, Any]:
    if os.name == "nt":
        return {
            "creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
        }
    return {"start_new_session": True}  # its own group, so killpg reaches the children


async def spawn(
    cli: str, argv: Sequence[str], *, env: Mapping[str, str]
) -> asyncio.subprocess.Process:
    """Start argv without a shell, in an empty folder, as a group of its own."""
    path = os.path.dirname(argv[0])
    env = dict(env)
    # `#!/usr/bin/env node` launchers need the node they were installed with, which
    # is missing from PATH when this app was started from a desktop icon.
    path_key = next((k for k in env if k.upper() == "PATH"), "PATH")
    if path:
        env[path_key] = os.pathsep.join(p for p in (env.get(path_key), path) if p)
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            limit=LINE_LIMIT,
            cwd=str(scratch("workspace")),
            env=env,
            **_platform_options(),
        )
        _live.add(proc)
        return proc
    except NotImplementedError as exc:
        raise LLMError(
            "unavailable",
            "This server cannot start other programs. On Windows, run it without --reload.",
            provider=cli,
        ) from exc
    except FileNotFoundError as exc:
        raise LLMError(
            "not_installed", f"{CLI_LABELS[cli]} could not be started: {argv[0]} is missing.",
            provider=cli,
        ) from exc
    except OSError as exc:
        raise LLMError(
            "unavailable", f"{CLI_LABELS[cli]} could not be started: {exc.strerror or exc}.",
            provider=cli,
        ) from exc


def kill_tree(proc: asyncio.subprocess.Process) -> None:
    """Kill the process and everything it started. Never waits, never raises."""
    children: list[psutil.Process] = []
    if proc.returncode is None:
        try:
            # OpenCode 2 starts its server in another process group.
            children = psutil.Process(proc.pid).children(recursive=True)
        except psutil.Error:
            pass
    if os.name != "nt":
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if proc.returncode is None:
        try:
            proc.kill()
        except (ProcessLookupError, PermissionError):
            pass
    for child in children:
        try:
            child.kill()  # checks that the pid still is that process
        except psutil.Error:
            pass


class CliProcess:
    """A running CLI. Use as ``async with await CliProcess.start(...)``."""

    def __init__(
        self,
        cli: str,
        proc: asyncio.subprocess.Process,
        timeouts: Timeouts,
        on_stderr: Callable[[str], LLMError | None] | None,
    ) -> None:
        self.cli = cli
        self._proc = proc
        self._timeouts = timeouts
        now = asyncio.get_running_loop().time()
        self._deadline = now + timeouts.total
        self._idle_deadline = now + timeouts.idle
        # Why it is not getting anywhere, as far as it told us.
        self._problem: LLMError | None = None
        self._fatal: LLMError | None = None
        self._stderr = bytearray()
        self._on_stderr = on_stderr
        self._stderr_task = asyncio.create_task(self._drain_stderr())

    @classmethod
    async def start(
        cls,
        cli: str,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        timeouts: Timeouts,
        on_stderr: Callable[[str], LLMError | None] | None = None,
    ) -> "CliProcess":
        proc = await spawn(cli, argv, env=child_env(cli, env))
        return cls(cli, proc, timeouts, on_stderr)

    async def __aenter__(self) -> "CliProcess":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close(grace=0.0 if exc_type else _EXIT_GRACE)

    # -- stderr --------------------------------------------------------------

    async def _drain_stderr(self) -> None:
        stream = self._proc.stderr
        assert stream is not None
        pending = b""
        while chunk := await stream.read(65536):
            self._stderr += chunk
            del self._stderr[:-_STDERR_TAIL]
            if self._on_stderr is None:
                continue
            *lines, pending = (pending + chunk).split(b"\n")
            pending = pending[-_STDERR_TAIL:]
            for line in lines:
                fatal = self._on_stderr(line.decode("utf-8", "replace"))
                if fatal is not None and self._fatal is None:
                    self._fatal = fatal
                    kill_tree(self._proc)  # wakes read() up

    # -- timing --------------------------------------------------------------

    def progress(self) -> None:
        """The answer is moving: restart the idle clock."""
        self._problem = None
        self._idle_deadline = asyncio.get_running_loop().time() + self._timeouts.idle

    def stalled(self, problem: LLMError) -> None:
        """The CLI is retrying by itself; give it a limited time to succeed."""
        self._problem = problem
        limit = asyncio.get_running_loop().time() + self._timeouts.stall
        self._idle_deadline = min(self._idle_deadline, limit)

    def _remaining(self, wait: float | None) -> float:
        now = asyncio.get_running_loop().time()
        left = min(self._deadline, self._idle_deadline) - now
        return max(0.0, left if wait is None else min(left, wait))

    def _timed_out(self) -> LLMError:
        return self._problem or failure(self.cli, "timeout")

    # -- messages ------------------------------------------------------------

    async def send(self, message: dict) -> None:
        stdin = self._proc.stdin
        assert stdin is not None
        # One line even if the text holds U+2028 and friends: json escapes them.
        stdin.write(json.dumps(message).encode() + b"\n")
        try:
            async with asyncio.timeout(self._remaining(None)):
                await stdin.drain()
        except TimeoutError as exc:
            raise self._timed_out() from exc
        except (BrokenPipeError, ConnectionResetError):
            pass  # it has gone; read() reports why

    def end_input(self) -> None:
        if self._proc.stdin is not None:
            self._proc.stdin.close()

    async def read(self, wait: float | None = None) -> dict:
        """The next JSON object. Raises LLMError on a timeout or when it exited."""
        assert self._proc.stdout is not None
        while True:
            try:
                async with asyncio.timeout(self._remaining(wait)):
                    line = await self._proc.stdout.readline()
            except TimeoutError as exc:
                raise self._timed_out() from exc
            except ValueError as exc:
                raise failure(self.cli, "server", "sent an oversized message") from exc
            if not line:
                raise await self._exited()
            try:
                message = json.loads(line)
            except (ValueError, RecursionError):
                continue  # banners and warnings
            if isinstance(message, dict):
                return message

    async def _exited(self) -> LLMError:
        if self._fatal is not None:
            return self._fatal
        try:
            async with asyncio.timeout(2.0):
                await self._proc.wait()
                await asyncio.shield(self._stderr_task)
        except TimeoutError:
            pass
        if self._problem is not None:
            return self._problem
        return exit_failure(
            self.cli, self._proc.returncode, self._stderr.decode("utf-8", "replace")
        )

    # -- end -----------------------------------------------------------------

    async def close(self, grace: float = 0.0) -> None:
        try:
            if grace and self._proc.returncode is None:
                self.end_input()
                try:
                    async with asyncio.timeout(grace):
                        await self._proc.wait()
                except TimeoutError:
                    pass
        finally:
            # Also when we are cancelled while waiting: nothing may stay behind.
            kill_tree(self._proc)
            self._stderr_task.cancel()
            _live.discard(self._proc)
        try:
            async with asyncio.timeout(5.0):
                await self._proc.wait()
        except TimeoutError:
            log.warning("%s (pid %s) did not end after a kill", self.cli, self._proc.pid)


async def run(
    cli: str, argv: Sequence[str], *, env: Mapping[str, str] | None = None, timeout: float = 15.0
) -> tuple[int, str]:
    """Run a short informational command: (exit code, stdout, or stderr if that is empty)."""
    proc = await spawn(cli, argv, env=child_env(cli, env))
    try:
        async with asyncio.timeout(timeout):
            out, err = await proc.communicate()
    except TimeoutError as exc:
        raise failure(cli, "timeout") from exc
    finally:
        kill_tree(proc)
        _live.discard(proc)
    text = (out.strip() or err.strip()).decode("utf-8", "replace")
    return proc.returncode or 0, text[: _STDERR_TAIL]


def kill_all() -> None:
    """Last resort at interpreter exit; ``shutdown`` is the orderly way."""
    for proc in list(_live):
        kill_tree(proc)


async def shutdown() -> None:
    """End every running CLI. Whoever still reads from one gets an LLMError."""
    procs = list(_live)
    kill_all()
    if procs:
        await asyncio.wait([asyncio.ensure_future(p.wait()) for p in procs], timeout=5.0)
    _live.difference_update(procs)


atexit.register(kill_all)
