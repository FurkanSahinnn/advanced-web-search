"""Claude Code: ``claude -p`` with JSON lines on both sides.

Lockdown, checked against 2.1.358 by recording the API requests it makes:
  * ``--tools ""`` leaves the model without a single tool. ``--safe-mode``,
    ``--setting-sources ""`` and ``--strict-mcp-config`` keep out CLAUDE.md, hooks,
    plugins, skills and MCP servers.
  * That is NOT enough: Claude Code replaces ``@/some/file`` in a message with the
    file's contents before the model is asked, tools or not. A web page could use
    that to read the user's files. CLAUDE_CODE_DISABLE_ATTACHMENTS and the deny
    rule for Read each stop it.
Policies an administrator installed on the machine still apply (also their hooks).
``--bare`` would be simpler but ignores the subscription login.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from ..errors import LLMError
from . import process
from .base import (
    Event,
    Limits,
    LimitWindow,
    Model,
    Probe,
    Text,
    Timeouts,
    Turn,
    Usage,
    count,
    failure,
    is_number,
    iso,
    items,
    kind_for,
    limit_window,
    obj,
    string,
)
from .discovery import Installed
from .env import prompt_file

_SETTINGS = json.dumps({"permissions": {"deny": ["Read"]}, "disableAllHooks": True})
_ENV = {
    "CLAUDE_CODE_DISABLE_ATTACHMENTS": "1",
    # Its default of 10 retries takes minutes and is silent for the user.
    "CLAUDE_CODE_MAX_RETRIES": "3",
    "DISABLE_AUTOUPDATER": "1",
}
_MINUTES = {"five_hour": 300, "seven_day": 10080}


def arguments(turn: Turn | None, system_file: Path | None) -> list[str]:
    args = [
        "-p",
        "--output-format", "stream-json",
        "--input-format", "stream-json",
        "--include-partial-messages",
        "--verbose",
        "--safe-mode",
        "--strict-mcp-config",
        "--disable-slash-commands",
        "--setting-sources", "",
        "--settings", _SETTINGS,
        "--tools", "",
        "--no-session-persistence",
    ]
    if turn and turn.model:
        args += ["--model", turn.model]
    if turn and turn.effort:
        args += ["--effort", turn.effort]
    if system_file:
        args += ["--system-prompt-file", str(system_file)]
    return args


def _env(cli: Installed) -> dict[str, str]:
    return {**_ENV, **({"CLAUDE_CONFIG_DIR": cli.config_dir} if cli.config_dir else {})}


async def stream(cli: Installed, turn: Turn, timeouts: Timeouts) -> AsyncIterator[Event]:
    with prompt_file(turn.system) as system_file:
        async with await process.CliProcess.start(
            "claude", [*cli.argv, *arguments(turn, system_file)],
            env=_env(cli), timeouts=timeouts,
        ) as proc:
            await proc.send({
                "type": "user",
                "message": {"role": "user", "content": [{"type": "text", "text": turn.prompt}]},
            })
            answered = False
            resets_at = None
            while True:
                msg = await proc.read()
                kind = msg.get("type")
                if kind == "system" and msg.get("subtype") == "api_retry":
                    proc.stalled(_error(msg.get("error_status"), str(msg.get("error") or "")))
                    continue
                proc.progress()
                if kind == "stream_event":
                    delta = obj(obj(msg.get("event")).get("delta"))
                    text = delta.get("text")
                    if delta.get("type") == "text_delta" and isinstance(text, str) and text:
                        answered = True
                        yield Text(text)
                elif kind == "rate_limit_event":
                    info = obj(msg.get("rate_limit_info"))
                    if info.get("status") == "rejected":
                        resets_at = iso(info.get("resetsAt"))
                    if windows := _event_limits(info):
                        yield Limits(windows)
                elif kind == "result":
                    if usage := obj(msg.get("usage")):
                        yield _usage(usage)
                    if msg.get("is_error") or msg.get("subtype") != "success":
                        raise _result_error(msg, resets_at)
                    if not answered and isinstance(msg.get("result"), str) and msg["result"]:
                        yield Text(msg["result"])
                    return


def _usage(raw: dict) -> Usage:
    return Usage(
        input_tokens=sum(count(raw.get(k)) for k in (
            "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
        )),
        output_tokens=count(raw.get("output_tokens")),  # thinking is included
    )


def _event_limits(info: dict) -> tuple[LimitWindow, ...]:
    out = []
    for name, raw in obj(info.get("unifiedWindows")).items():
        used = obj(raw).get("utilization")
        if name in _MINUTES and is_number(used):
            out.append(limit_window(_MINUTES[name], used * 100, iso(obj(raw).get("resetsAt"))))
    return tuple(w for w in out if w)


def _error(status: Any, text: str, resets_at: str | None = None) -> LLMError:
    kind = kind_for(status if is_number(status) else None, text)
    return failure("claude", kind, text, resets_at=resets_at if kind == "rate_limit" else None)


def _result_error(msg: dict, resets_at: str | None) -> LLMError:
    errors = [e for e in msg.get("errors") or [] if isinstance(e, str)]
    text = "; ".join(errors) or string(msg.get("result")) or string(msg.get("subtype")) or ""
    return _error(msg.get("api_error_status"), text, resets_at)


# --------------------------------------------------------------------------- #
# Status, without asking a model anything
# --------------------------------------------------------------------------- #

async def _control(proc: process.CliProcess, subtype: str) -> dict:
    await proc.send({
        "type": "control_request", "request_id": subtype, "request": {"subtype": subtype},
    })
    while True:
        msg = await proc.read()
        response = obj(msg.get("response"))
        if msg.get("type") == "control_response" and response.get("request_id") == subtype:
            if response.get("subtype") != "success":
                raise failure("claude", "server", str(response.get("error") or f"{subtype} failed"))
            return obj(response.get("response"))


async def probe(cli: Installed, version: str, timeout: float) -> Probe:
    timeouts = Timeouts(idle=timeout, total=timeout)
    async with await process.CliProcess.start(
        "claude", [*cli.argv, *arguments(None, None)], env=_env(cli), timeouts=timeouts,
    ) as proc:
        init = await _control(proc, "initialize")
        account = obj(init.get("account"))
        plan = string(account.get("subscriptionType"))
        name = string(account.get("email")) or string(account.get("organization"))
        signed_in = bool(plan or name) or await _logged_in(cli)
        limits: tuple[LimitWindow, ...] = ()
        if signed_in:
            try:
                # The answer also describes how the person works; take the limits only.
                limits = _usage_limits(await _control(proc, "get_usage"))
            except LLMError:
                pass  # an experimental request: the status is complete without it
        return Probe(
            signed_in=signed_in,
            version=string(init.get("claude_code_version")) or version,
            account=name,
            plan=plan,
            models=_models(init.get("models")),
            limits=limits,
        )


async def _logged_in(cli: Installed) -> bool:
    """For accounts that `initialize` does not describe, e.g. a long-lived token."""
    _, output = await process.run(
        "claude", [*cli.argv, "auth", "status"], env=_env(cli), timeout=10.0
    )
    try:
        return obj(json.loads(output)).get("loggedIn") is True
    except ValueError:
        return False


def _usage_limits(response: dict) -> tuple[LimitWindow, ...]:
    raw = obj(response.get("rate_limits"))
    out = []
    for name, minutes in _MINUTES.items():
        window = obj(raw.get(name))
        out.append(limit_window(minutes, window.get("utilization"), string(window.get("resets_at"))))
    return tuple(w for w in out if w)


def _models(raw: Any) -> tuple[Model, ...]:
    rows = [r for r in items(raw) if string(r.get("value"))]
    default = next((r for r in rows if r["value"] == "default"), {})
    out: list[Model] = []
    for row in rows:
        if row is default:
            continue
        resolved = row.get("resolvedModel")
        out.append(Model(
            id=row["value"],
            label=string(row.get("displayName")) or row["value"],
            efforts=tuple(e for e in row.get("supportedEffortLevels") or [] if isinstance(e, str)),
            is_default=bool(resolved) and resolved == default.get("resolvedModel")
            and not any(m.is_default for m in out),
            description=string(row.get("description")) or "",
        ))
    return tuple(out)
