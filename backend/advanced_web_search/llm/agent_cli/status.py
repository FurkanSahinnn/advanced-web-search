"""What the user's CLIs can do right now, without spending any of their quota.

Nothing here is persisted: a probe is cached for a few minutes, and between probes the
real calls keep it current (limits, "signed out", "limit reached").
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from ..errors import LLMError
from ..model_ids import CLI_LABELS, CLI_PROVIDERS
from . import claude, codex, discovery, opencode
from .base import (
    INSTALL_COMMANDS,
    LOGIN_COMMANDS,
    Limits,
    LimitWindow,
    Model,
    Probe,
)
from .presets import CLAUDE_FALLBACK, role_presets

log = logging.getLogger("advanced_web_search.agent_cli")

State = Literal[
    "checking", "not_installed", "signed_out", "ready", "limit_reached", "error", "unreachable"
]
ADAPTERS = {"claude": claude, "codex": codex, "opencode": opencode}

TTL = 300.0
# Someone who is told to install or sign in comes back right after doing it.
TTL_PROBLEM = 10.0
PROBE_BUDGET = 20.0
# A limit without a known reset time is believed for this long.
_LIMIT_MEMORY = 900.0


@dataclass(frozen=True)
class Record:
    """The last probe of one CLI."""
    key: tuple
    at: float  # time.monotonic()
    checked_at: str
    state: State
    installed: Optional[discovery.Installed] = None
    probe: Optional[Probe] = None
    error: Optional[str] = None


_records: dict[str, Record] = {}
_tasks: dict[str, asyncio.Task[Record]] = {}
# cli -> epoch seconds until which a "limit reached" answer is believed
_limited: dict[str, float] = {}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _epoch(iso: str | None) -> float | None:
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _key(cli: str) -> tuple:
    saved = discovery.saved_config(cli)
    return (saved["path"], saved["config_dir"])


# --------------------------------------------------------------------------- #
# Probing
# --------------------------------------------------------------------------- #

async def _probe(cli: str) -> Record:
    key = await asyncio.to_thread(_key, cli)
    installed: discovery.Installed | None = None
    found: Probe | None = None
    error: str | None = None
    state: State
    try:
        installed = await asyncio.to_thread(discovery.find, cli)
        if installed is None:
            missing = discovery.not_found(cli)
            state = "unreachable" if discovery.in_container() else "not_installed"
            error = missing.message
        else:
            async with asyncio.timeout(PROBE_BUDGET):
                version = await discovery.version(installed)
                # Known even if the rest fails, and worth showing then.
                found = Probe(signed_in=False, version=version)
                found = await ADAPTERS[cli].probe(installed, version, PROBE_BUDGET)
            state = "ready" if found.signed_in else "signed_out"
    except LLMError as exc:
        state, error = ("signed_out" if exc.kind == "auth" else "error"), exc.message
    except TimeoutError:
        state, error = "error", f"{CLI_LABELS[cli]} did not answer in {PROBE_BUDGET:g} seconds."
    except Exception as exc:  # e.g. the file vanished
        log.warning("probing %s failed", cli, exc_info=True)
        state, error = "error", f"{CLI_LABELS[cli]} could not be checked ({type(exc).__name__})."
    return Record(key, time.monotonic(), _now_iso(), state, installed, found, error)


def _start(cli: str) -> asyncio.Task[Record]:
    """The running probe of a CLI, or a new one."""
    task = _tasks.get(cli)
    # A task of a closed event loop (tests, doctor) will never finish.
    if task is not None and not task.done() and task.get_loop() is asyncio.get_running_loop():
        return task

    async def body() -> Record:
        record = await _probe(cli)
        _records[cli] = record
        return record

    _tasks[cli] = task = asyncio.create_task(body(), name=f"probe-{cli}")
    return task


async def _fresh(cli: str) -> Record | None:
    record = _records.get(cli)
    if record is None or record.key != await asyncio.to_thread(_key, cli):
        return None
    ttl = TTL if record.state == "ready" else TTL_PROBLEM
    return record if time.monotonic() - record.at < ttl else None


async def get(cli: str, *, refresh: bool = False, wait: float | None = None) -> dict[str, Any]:
    """The status of one CLI. With ``wait``, "checking" if it takes longer than that."""
    record = None if refresh else await _fresh(cli)
    if record is None:
        # Shielded: a client that goes away must not end a probe others wait for.
        try:
            async with asyncio.timeout(wait):
                record = await asyncio.shield(_start(cli))
        except TimeoutError:
            record = None
    return await asyncio.to_thread(_describe, cli, record)


async def get_all(*, refresh: bool = False, wait: float | None = None) -> list[dict[str, Any]]:
    return list(await asyncio.gather(
        *(get(cli, refresh=refresh, wait=wait) for cli in CLI_PROVIDERS)
    ))


async def close() -> None:
    """Stop probes that are still running (app shutdown)."""
    loop = asyncio.get_running_loop()
    tasks = [t for t in _tasks.values() if not t.done() and t.get_loop() is loop]
    for task in tasks:
        task.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)
    _tasks.clear()


# --------------------------------------------------------------------------- #
# The answer
# --------------------------------------------------------------------------- #

def _describe(cli: str, record: Record | None) -> dict[str, Any]:
    saved = discovery.saved_config(cli)
    installed = record.installed if record else None
    probe = record.probe if record and record.probe else Probe(signed_in=False)
    state: State = record.state if record else "checking"
    limits = _current(probe.limits)
    if state == "ready" and _limit_reached(cli, limits):
        state = "limit_reached"
    return {
        "id": cli,
        "label": CLI_LABELS[cli],
        "state": state,
        "version": probe.version,
        "path": str(installed.path) if installed else None,
        "path_source": installed.source if installed else None,
        "custom_path": saved["path"],
        "config_dir": saved["config_dir"],
        "account": probe.account if state != "signed_out" else None,
        "plan": probe.plan if state != "signed_out" else None,
        "models": [_model(m) for m in _models(cli, probe)],
        "limits": [
            {"id": w.id, "label": w.label, "used_percent": w.used_percent,
             "resets_at": w.resets_at}
            for w in limits
        ],
        "searched_paths": [str(path) for path, _ in discovery.candidates(cli)],
        "login_command": LOGIN_COMMANDS[cli],
        "install_command": INSTALL_COMMANDS[cli],
        "error": record.error if record else None,
        "checked_at": record.checked_at if record else None,
        "presets": role_presets(cli, probe.models),
    }


def _models(cli: str, probe: Probe) -> tuple[Model, ...]:
    return probe.models or (CLAUDE_FALLBACK if cli == "claude" else ())


def _model(model: Model) -> dict[str, Any]:
    return {
        "id": model.id, "label": model.label, "efforts": list(model.efforts),
        "default_effort": model.default_effort, "is_default": model.is_default,
    }


def _current(limits: tuple[LimitWindow, ...]) -> tuple[LimitWindow, ...]:
    """A window whose reset time has passed since the probe starts at zero again."""
    now = time.time()
    return tuple(
        replace(w, used_percent=0.0, resets_at=None)
        if (reset := _epoch(w.resets_at)) is not None and reset <= now else w
        for w in limits
    )


def _limit_reached(cli: str, limits: tuple[LimitWindow, ...]) -> bool:
    until = _limited.get(cli, 0.0)
    return time.time() < until or any(w.used_percent >= 100 for w in limits)


# --------------------------------------------------------------------------- #
# What real calls teach us
# --------------------------------------------------------------------------- #

def note_limits(cli: str, limits: Limits) -> None:
    record = _records.get(cli)
    if record and record.probe:
        by_id = {w.id: w for w in (*record.probe.limits, *limits.windows)}
        _records[cli] = replace(
            record, probe=replace(record.probe, limits=tuple(by_id.values()))
        )


def note_success(cli: str) -> None:
    _limited.pop(cli, None)
    record = _records.get(cli)
    if record and record.state == "signed_out":
        _records.pop(cli)  # signed in since; the next request finds out the details


def note_failure(cli: str, error: LLMError) -> None:
    if error.kind == "rate_limit":
        until = _epoch(error.resets_at)
        _limited[cli] = until or time.time() + _LIMIT_MEMORY
    elif error.kind in ("auth", "not_installed"):
        _records.pop(cli, None)


def limit_reset(cli: str) -> str | None:
    """When a limit that was hit ends, if known; for errors that do not say."""
    record = _records.get(cli)
    windows = _current(record.probe.limits) if record and record.probe else ()
    return max((w.resets_at for w in windows if w.used_percent >= 100 and w.resets_at), default=None)


def known_models(cli: str) -> tuple[Model, ...]:
    """The models of the last probe; never starts one."""
    record = _records.get(cli)
    return record.probe.models if record and record.probe else ()


def known_problem(cli: str) -> str | None:
    """not_installed | signed_out | limit_reached | ... as far as known without a probe.

    Looks at the file system at most, so it is cheap enough for GET /settings.
    """
    record = _records.get(cli)
    if record is None or record.key != _key(cli):
        try:
            if discovery.find(cli) is None:
                return "unreachable" if discovery.in_container() else "not_installed"
        except LLMError:
            return "error"
        return "limit_reached" if _limit_reached(cli, ()) else None
    if record.state != "ready":
        return record.state
    limits = _current(record.probe.limits) if record.probe else ()
    return "limit_reached" if _limit_reached(cli, limits) else None


def reset_cache(cli: str | None = None) -> None:
    for name in (cli,) if cli else CLI_PROVIDERS:
        _records.pop(name, None)
        _limited.pop(name, None)
