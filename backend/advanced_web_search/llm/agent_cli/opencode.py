"""OpenCode through ``opencode acp`` (Agent Client Protocol, JSON-RPC 2.0).

Two major versions are in use (npm ``opencode-ai`` is 1.x, ``@opencode/cli`` 2.x); they
share the protocol but not the configuration format.

Lockdown, checked against 1.19.6 and 2.6.7 with a local fake model endpoint:
  * A profile of our own denies every tool; the requests then contain none.
  * OpenCode would still start the user's MCP servers and plugins and add their global
    instructions, because our settings are merged into theirs. So it gets an empty
    settings folder and an empty "home" to look for .opencode, .claude and .agents in.
    Only the model connection is copied from the user's file (see ``_user_settings``).
  * Logins stay usable: they are in the data folder, which is left alone.
  * The system prompt is given as a file reference. Written into the configuration
    directly, a "{file:...}" or "{env:...}" inside it would be expanded.
Settings that come from an administrator (/etc) or an organisation's login still apply.
"""

from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from ..errors import LLMError, iso_in
from . import process
from .base import (
    Event,
    Model,
    Probe,
    Text,
    Timeouts,
    Turn,
    Usage,
    count,
    failure,
    is_number,
    items,
    kind_for,
    obj,
    outdated,
    string,
)
from .discovery import Installed, version, version_tuple
from .env import prompt_file, scratch

log = logging.getLogger("advanced_web_search.agent_cli")

AGENT = "aws-text"
_DESCRIPTION = "Advanced Web Search: text only, no tools"

# What a different model connection needs, from either configuration format.
_USER_KEYS = ("provider", "providers", "model", "enabled_providers", "disabled_providers")


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

def _xdg(name: str, default: str) -> Path:
    return Path(os.getenv(name) or Path.home() / default)


def _strip_jsonc(text: str) -> str:
    """JSON with comments and trailing commas -> JSON; strings are left alone."""
    out = re.sub(
        r'("(?:[^"\\]|\\.)*")|//[^\n]*|/\*.*?\*/', lambda m: m[1] or " ", text, flags=re.S
    )
    return re.sub(r'("(?:[^"\\]|\\.)*")|,(?=\s*[}\]])', lambda m: m[1] or "", out, flags=re.S)


def _user_settings(config_dir: str | None) -> dict[str, Any]:
    """The model connection from the user's opencode.json: their own providers and default.

    These may hold a key the user wrote there. It is handed to the same user's OpenCode
    and nowhere else: never stored, logged or shown. Logins (auth.json) are not read.
    """
    folder = Path(
        config_dir or os.getenv("OPENCODE_CONFIG_DIR")
        or _xdg("XDG_CONFIG_HOME", ".config") / "opencode"
    )
    merged: dict[str, Any] = {}
    for name in ("config.json", "opencode.json", "opencode.jsonc"):
        try:
            data = json.loads(_strip_jsonc((folder / name).read_text(encoding="utf-8-sig")))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            log.debug("could not read %s", folder / name)
            continue
        merged.update({k: v for k, v in obj(data).items() if k in _USER_KEYS})
    return merged


def _profile(major: int, system_file: Path | None) -> dict[str, Any]:
    if system_file is None:
        system = "Answer in plain text."
    else:
        reference = str(system_file).replace("\\", "/")
        if "}" in reference:
            raise failure("opencode", "unavailable", "the temporary folder has an unusable name")
        system = f"{{file:{reference}}}"
    common = {"mode": "primary", "description": _DESCRIPTION}
    # The "title" agent would spend a model call on naming a session nobody sees.
    if major < 2:
        return {
            "default_agent": AGENT,
            "agent": {
                AGENT: {**common, "prompt": system, "permission": {"*": "deny"}},
                "title": {"disable": True},
            },
        }
    return {
        "default_agent": AGENT,
        "agents": {
            AGENT: {
                **common, "system": system,
                "permissions": [{"action": "*", "resource": "*", "effect": "deny"}],
            },
            "title": {"disabled": True},
        },
    }


def environment(major: int, system_file: Path | None, config_dir: str | None) -> dict[str, str]:
    env = {
        "OPENCODE_CONFIG_CONTENT": json.dumps(
            {**_user_settings(config_dir), **_profile(major, system_file)}
        ),
        "XDG_CONFIG_HOME": str(scratch("opencode-config")),
        "OPENCODE_TEST_HOME": str(scratch("opencode-home")),
        # Said explicitly, so that the lines above cannot move the logins.
        "XDG_DATA_HOME": str(_xdg("XDG_DATA_HOME", ".local/share")),
        "XDG_STATE_HOME": str(_xdg("XDG_STATE_HOME", ".local/state")),
        "XDG_CACHE_HOME": str(_xdg("XDG_CACHE_HOME", ".cache")),
        "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
        "OPENCODE_DISABLE_CLAUDE_CODE": "1",
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_DISABLE_FILEWATCHER": "1",
        "OPENCODE_PURE": "1",
    }
    if major < 2:
        # 1.x cannot delete a session over ACP, so keep ours out of the user's
        # history. In 2.x this database holds the logins.
        env["OPENCODE_DB"] = ":memory:"
    return env


def arguments(major: int) -> list[str]:
    # 1.x reports a failing request on stderr only and repeats it silently.
    return ["acp", "--print-logs", "--log-level", "ERROR"] if major < 2 else ["acp"]


# --------------------------------------------------------------------------- #
# Protocol
# --------------------------------------------------------------------------- #

class _Session:
    def __init__(self, proc: process.CliProcess, handshake: float) -> None:
        self.proc = proc
        self._handshake = handshake
        self._last_id = 0
        self.id = ""
        self.options: dict[str, dict] = {}

    async def _send(self, message: dict) -> None:
        await self.proc.send({"jsonrpc": "2.0", **message})

    async def request(self, method: str, params: dict) -> int:
        self._last_id += 1
        await self._send({"id": self._last_id, "method": method, "params": params})
        return self._last_id

    async def read(self, wait: float | None = None) -> dict:
        """The next response or notification; requests to us are declined."""
        while True:
            msg = await self.proc.read(wait)
            if "id" not in msg or "method" not in msg:
                update = obj(obj(msg.get("params")).get("update"))
                self._note_options(update.get("configOptions"))
                return msg
            await self._send(
                {"id": msg["id"], "result": {"outcome": {"outcome": "cancelled"}}}
                if msg["method"] == "session/request_permission"
                else {"id": msg["id"], "error": {"code": -32601, "message": "Not supported"}}
            )

    def _note_options(self, raw: Any) -> None:
        if isinstance(raw, list):
            self.options = {o["id"]: o for o in items(raw) if isinstance(o.get("id"), str)}

    async def call(self, method: str, params: dict, wait: float | None = None) -> dict:
        request_id = await self.request(method, params)
        while True:
            msg = await self.read(wait or self._handshake)
            if msg.get("id") == request_id:
                if msg.get("error") is not None:
                    raise _error(msg["error"])
                result = obj(msg.get("result"))
                self._note_options(result.get("configOptions"))
                return result

    async def open(self) -> dict:
        """Handshake and a session that is locked to our profile."""
        info = await self.call("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {
                "fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False,
            },
        })
        created = await self.call("session/new", {
            "cwd": str(scratch("workspace")), "mcpServers": [],
        })
        self.id = string(created.get("sessionId")) or ""
        if not self.id:
            raise failure("opencode", "server", "did not open a session")
        if AGENT not in self.values("mode"):
            raise outdated("opencode")
        await self.set("mode", AGENT)
        if self.options["mode"].get("currentValue") != AGENT:
            raise outdated("opencode")
        return info

    def values(self, option: str) -> list[str]:
        return [row["value"] for row in _choices(self.options.get(option))]

    async def set(self, option: str, value: str) -> None:
        await self.call("session/set_config_option", {
            "sessionId": self.id, "configId": option, "value": value,
        })

    async def delete(self) -> None:
        """Remove the session from the user's history; 1.x never stored it."""
        try:
            await self.call("session/delete", {"sessionId": self.id}, wait=2.0)
        except LLMError:
            pass


def _choices(option: dict | None) -> list[dict]:
    """The values of a select option, which may come in named groups."""
    out: list[dict] = []
    for row in items(obj(option).get("options")):
        if isinstance(row.get("value"), str):
            out.append(row)
        else:
            out += [r for r in items(row.get("options")) if isinstance(r.get("value"), str)]
    return out


def _error(raw: Any) -> LLMError:
    error = obj(raw)
    data = obj(error.get("data"))
    text = re.sub(r"^Internal error:\s*", "", string(error.get("message")) or "")
    name = string(data.get("errorName")) or ""
    status = data.get("status") if is_number(data.get("status")) else None
    if error.get("code") == -32000:  # ACP: authentication required
        status = 401
    kind = kind_for(status, f"{name} {text}")
    delay = data.get("retryAfterMs")
    resets_at = iso_in(delay / 1000) if kind == "rate_limit" and is_number(delay) else None
    return failure("opencode", kind, text or name, resets_at=resets_at)


# A used-up quota does not come back in seconds, unlike a per-minute limit.
_QUOTA = re.compile(r"usage limit|free|quota|credit|balance|billing|subscribe", re.I)
_LOG_ERROR = re.compile(r'message="stream error".*?error\.error="((?:[^"\\]|\\.)*)"')


def _watch_log(state: dict[str, process.CliProcess]):
    """1.x repeats a refused request for ever; its log is the only place that says so."""
    def on_line(line: str) -> LLMError | None:
        match = _LOG_ERROR.search(line)
        if match is None:
            return None
        text = re.sub(r"^(?:AI_)?\w*Error:\s*", "", match[1])
        kind = kind_for(text=text)
        error = failure("opencode", kind, text)
        if kind == "auth" or (kind == "rate_limit" and _QUOTA.search(text)):
            return error
        if "proc" in state:
            state["proc"].stalled(error)
        return None
    return on_line


async def _start(
    cli: Installed, major: int, system_file: Path | None, timeouts: Timeouts
) -> process.CliProcess:
    state: dict[str, process.CliProcess] = {}
    state["proc"] = await process.CliProcess.start(
        "opencode",
        [*cli.argv, *arguments(major)],
        env=environment(major, system_file, cli.config_dir),
        timeouts=timeouts,
        on_stderr=_watch_log(state) if major < 2 else None,
    )
    return state["proc"]


async def stream(cli: Installed, turn: Turn, timeouts: Timeouts) -> AsyncIterator[Event]:
    major = version_tuple(await version(cli))[0]
    with prompt_file(turn.system) as system_file:
        async with await _start(cli, major, system_file, timeouts) as proc:
            session = _Session(proc, timeouts.handshake)
            await session.open()
            try:
                if turn.model:
                    await _choose(session, "model", turn.model)
                if turn.effort:
                    await _choose(session, "effort", turn.effort)
                request = await session.request("session/prompt", {
                    "sessionId": session.id, "prompt": [{"type": "text", "text": turn.prompt}],
                })
                proc.progress()
                while True:
                    msg = await session.read()
                    if msg.get("id") == request:
                        break
                    params = obj(msg.get("params"))
                    if msg.get("method") != "session/update" or params.get("sessionId") != session.id:
                        continue
                    proc.progress()
                    update = obj(params.get("update"))
                    content = obj(update.get("content"))
                    text = content.get("text")
                    if (
                        update.get("sessionUpdate") == "agent_message_chunk"
                        and content.get("type") == "text" and isinstance(text, str) and text
                    ):
                        yield Text(text)
                if msg.get("error") is not None:
                    raise _error(msg["error"])
                result = obj(msg.get("result"))
                if usage := obj(result.get("usage")):
                    yield _usage(usage)
                if result.get("stopReason") == "cancelled":
                    raise failure("opencode", "server", "the request was cancelled")
            except LLMError:
                if major >= 2:
                    await session.delete()
                raise
            if major >= 2:
                await session.delete()


async def _choose(session: _Session, option: str, value: str) -> None:
    allowed = session.values(option)
    if value not in allowed:
        what = f"the model {value} is" if option == "model" else f"the effort level {value} is"
        hint = f" (available: {', '.join(allowed[:12])})" if allowed else ""
        raise failure("opencode", "bad_request", f"{what} not available{hint}")
    await session.set(option, value)


def _usage(raw: dict) -> Usage:
    return Usage(
        input_tokens=sum(count(raw.get(k)) for k in (
            "inputTokens", "cachedReadTokens", "cachedWriteTokens",
        )),
        output_tokens=count(raw.get("outputTokens")) + count(raw.get("thoughtTokens")),
    )


# --------------------------------------------------------------------------- #
# Status, without asking a model anything
# --------------------------------------------------------------------------- #

async def probe(cli: Installed, cli_version: str, timeout: float) -> Probe:
    """OpenCode has no single account: ready means that it offers a model."""
    major = version_tuple(cli_version)[0]
    timeouts = Timeouts(handshake=timeout, idle=timeout, total=timeout)
    async with await _start(cli, major, None, timeouts) as proc:
        session = _Session(proc, timeout)
        info = await session.open()
        option = session.options.get("model")
        current = obj(option).get("currentValue")
        models = tuple(
            Model(
                id=row["value"],
                label=string(row.get("name")) or row["value"],
                # Known for the selected model only.
                efforts=tuple(e for e in session.values("effort") if e != "default")
                if row["value"] == current else (),
                is_default=row["value"] == current,
            )
            for row in _choices(option)
        )
        if major >= 2:
            await session.delete()
        return Probe(
            signed_in=bool(models),
            version=string(obj(info.get("agentInfo")).get("version")) or cli_version,
            models=models,
        )
