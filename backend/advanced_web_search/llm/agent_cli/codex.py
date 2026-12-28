"""Codex through ``codex app-server`` (JSON lines, no "jsonrpc" field).

Lockdown, checked against 0.180.0 by pointing it at a local fake model endpoint and
reading the requests:
  * By default a thread offers the model a shell with read access to the whole disk,
    apply_patch, image viewing, subagents and the user's MCP servers. A read-only
    sandbox does not change that, and feature flags remove only some of it.
  * ``isolatedDynamicTools`` starts a thread "without inherited instructions, MCP or
    built-in tools": the request then has no tools, no AGENTS.md and no skills, and no
    MCP server, hook or notify program is started. It exists since 0.179.0. Older
    versions ignore the field, so its echo in the reply is required before any text
    is sent.
  * ``environments: []``, the read-only sandbox and the "never" approval policy stay as
    a second line; requests from the server are refused.
What the user's config.toml sets for the model connection (provider, its auth command,
default model and effort) still applies, and Codex keeps its own logs in CODEX_HOME.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from ... import __version__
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
    outdated,
    string,
)
from .discovery import Installed, version_tuple

MIN_VERSION = (0, 179, 0)

# These two turn one request into delegated or endless work.
_EXCLUDED_EFFORTS = {"ultra", "persistent"}

_INFO_STATUS = {
    "usageLimitExceeded": 429, "rateLimitExceeded": 429, "sessionBudgetExceeded": 429,
    "apiKeySpendLimitExceeded": 429, "projectSpendLimitExceeded": 429,
    "organizationSpendLimitExceeded": 429, "gatewaySpendLimitExceeded": 429,
    "unauthorized": 401,
    "badRequest": 400, "contextWindowExceeded": 400, "modelNotFound": 400,
    "cyberPolicy": 400, "bioPolicy": 400, "misalignmentPolicyViolation": 400,
    "inferenceHookDenied": 400,
    "serverOverloaded": 503, "flexUnavailable": 503, "policyCapacityUnavailable": 503,
    "internalServerError": 500, "other": 500, "sandboxError": 500, "tooManyDenials": 500,
}


class _Server:
    """Requests and notifications of one app-server process."""

    def __init__(self, proc: process.CliProcess, handshake: float) -> None:
        self.proc = proc
        self._handshake = handshake
        self._last_id = 0

    async def request(self, method: str, params: dict) -> int:
        self._last_id += 1
        await self.proc.send({"id": self._last_id, "method": method, "params": params})
        return self._last_id

    async def read(self, wait: float | None = None) -> dict:
        """The next response or notification; requests to us are refused."""
        while True:
            msg = await self.proc.read(wait)
            if "id" in msg and "method" in msg:
                await self.proc.send({
                    "id": msg["id"],
                    "error": {"code": -32601, "message": "This client supports no requests"},
                })
                continue
            return msg

    async def call(self, method: str, params: dict) -> dict:
        """Send a request and wait for its result; notifications are dropped."""
        request_id = await self.request(method, params)
        while True:
            msg = await self.read(self._handshake)
            if msg.get("id") == request_id:
                if msg.get("error") is not None:
                    raise turn_error(msg["error"])
                return obj(msg.get("result"))

    async def initialize(self) -> dict:
        result = await self.call("initialize", {
            "clientInfo": {
                "name": "advanced_web_search", "title": "Advanced Web Search",
                "version": __version__,
            },
            "capabilities": {"experimentalApi": True},
        })
        await self.proc.send({"method": "initialized"})
        return result


def _env(cli: Installed) -> dict[str, str]:
    return {"CODEX_HOME": cli.config_dir} if cli.config_dir else {}


async def _start(cli: Installed, timeouts: Timeouts) -> process.CliProcess:
    return await process.CliProcess.start(
        "codex", [*cli.argv, "app-server"], env=_env(cli), timeouts=timeouts,
    )


def _signed_in(account: dict) -> bool:
    # A model provider from the user's own config.toml may need no OpenAI login.
    return bool(account.get("account")) or account.get("requiresOpenaiAuth") is False


async def stream(cli: Installed, turn: Turn, timeouts: Timeouts) -> AsyncIterator[Event]:
    if turn.effort in _EXCLUDED_EFFORTS:
        raise failure("codex", "bad_request", f"the effort level {turn.effort} is not supported here")
    async with await _start(cli, timeouts) as proc:
        server = _Server(proc, timeouts.handshake)
        await server.initialize()
        # Signed out, Codex would retry for minutes and never say why.
        if not _signed_in(await server.call("account/read", {})):
            raise failure("codex", "auth")
        thread = await server.call("thread/start", {
            "ephemeral": True,
            "isolatedDynamicTools": True,
            "environments": [],
            "sandbox": "read-only",
            "approvalPolicy": "never",
            # Text given as base instructions is sent twice to current models.
            "baseInstructions": "",
            "developerInstructions": turn.system,
            **({"model": turn.model} if turn.model else {}),
        })
        thread_id = obj(thread.get("thread")).get("id")
        if thread.get("isolatedDynamicTools") is not True or not isinstance(thread_id, str):
            raise outdated("codex")
        turn_request = await server.request("turn/start", {
            "threadId": thread_id,
            "input": [{"type": "text", "text": turn.prompt, "text_elements": []}],
            **({"effort": turn.effort} if turn.effort else {}),
        })
        proc.progress()

        streamed: set[str] = set()
        commentary: dict[str, str] = {}  # item id -> text; not part of the answer
        usage: Usage | None = None
        windows: tuple[LimitWindow, ...] = ()
        while True:
            msg = await server.read()
            if msg.get("id") == turn_request and msg.get("error") is not None:
                raise turn_error(msg["error"])
            method, params = msg.get("method"), obj(msg.get("params"))
            if method == "account/rateLimits/updated":
                if windows := _windows(obj(params.get("rateLimits"))):
                    yield Limits(windows)
                continue
            if params.get("threadId") != thread_id:
                continue
            if method == "error":
                error = turn_error(params.get("error"))
                if params.get("willRetry") is True:
                    proc.stalled(error)
                # Otherwise turn/completed follows with the same error.
                continue
            proc.progress()
            item = obj(params.get("item"))
            if method == "item/started" and item.get("phase") == "commentary":
                commentary[str(item.get("id"))] = ""
            elif method == "item/agentMessage/delta":
                item_id, delta = str(params.get("itemId")), params.get("delta")
                if item_id not in commentary and isinstance(delta, str) and delta:
                    streamed.add(item_id)
                    yield Text(delta)
            elif method == "item/completed" and item.get("type") == "agentMessage":
                item_id, text = str(item.get("id")), item.get("text")
                if not isinstance(text, str) or not text or item_id in streamed:
                    continue
                if item_id in commentary or item.get("phase") == "commentary":
                    commentary[item_id] = text
                else:
                    streamed.add(item_id)
                    yield Text(text)
            elif method == "thread/tokenUsage/updated":
                total = obj(obj(params.get("tokenUsage")).get("total"))
                usage = Usage(count(total.get("inputTokens")), count(total.get("outputTokens")))
            elif method == "turn/completed":
                if usage is not None:
                    yield usage
                done = obj(params.get("turn"))
                if done.get("status") == "completed":
                    if not streamed and any(commentary.values()):
                        yield Text("\n\n".join(filter(None, commentary.values())))
                    return
                error = turn_error(done.get("error"))
                if error.kind == "rate_limit":
                    windows = await _read_limits(server) or windows
                    if windows:
                        yield Limits(windows)
                    error = LLMError(
                        "rate_limit", error.message, provider="codex", resets_at=_reset(windows)
                    )
                raise error


def turn_error(raw: Any) -> LLMError:
    error = obj(raw)
    info = error.get("codexErrorInfo")
    status = _INFO_STATUS.get(info) if isinstance(info, str) else None
    if isinstance(info, dict):
        # e.g. {"httpConnectionFailed": {"httpStatusCode": 401}}
        codes = [obj(v).get("httpStatusCode") for v in info.values()]
        status = next((c for c in codes if is_number(c)), None)
    text = string(error.get("message")) or ""
    detail = string(error.get("additionalDetails")) or text
    kind = kind_for(status, detail)
    if status is None and isinstance(info, dict) and kind == "server":
        kind = "unavailable"  # it never got as far as an HTTP status
    return failure("codex", kind, detail)


def _windows(snapshot: dict) -> tuple[LimitWindow, ...]:
    out = []
    for name in ("primary", "secondary"):
        raw = obj(snapshot.get(name))
        out.append(limit_window(
            raw.get("windowDurationMins"), raw.get("usedPercent"), iso(raw.get("resetsAt"))
        ))
    return tuple(w for w in out if w)


def _reset(windows: tuple[LimitWindow, ...]) -> str | None:
    """When work can go on: the latest reset among the windows that are used up."""
    return max((w.resets_at for w in windows if w.used_percent >= 100 and w.resets_at), default=None)


async def _read_limits(server: _Server) -> tuple[LimitWindow, ...]:
    try:
        result = await server.call("account/rateLimits/read", {})
    except LLMError:
        return ()
    by_id = obj(result.get("rateLimitsByLimitId"))
    return _windows(obj(by_id.get("codex")) or obj(result.get("rateLimits")))


# --------------------------------------------------------------------------- #
# Status, without asking a model anything
# --------------------------------------------------------------------------- #

async def probe(cli: Installed, version: str, timeout: float) -> Probe:
    if version_tuple(version) < MIN_VERSION:
        raise outdated("codex")
    async with await _start(cli, Timeouts(handshake=timeout, idle=timeout, total=timeout)) as proc:
        server = _Server(proc, timeout)
        await server.initialize()
        state = await server.call("account/read", {})
        account = obj(state.get("account"))
        signed_in = _signed_in(state)
        models = await _models(server)
        limits = await _read_limits(server) if account.get("type") == "chatgpt" else ()
        return Probe(
            signed_in=signed_in,
            version=version,
            account=string(account.get("email")),
            plan=_plan(account),
            models=models,
            limits=limits,
        )


def _plan(account: dict) -> str | None:
    kind = account.get("type")
    if kind == "apiKey":
        return "API key"
    plan = string(account.get("planType"))
    if kind != "chatgpt" or not plan or plan == "unknown":
        return None
    return "ChatGPT " + plan.replace("_", " ").title()


async def _models(server: _Server) -> tuple[Model, ...]:
    out: list[Model] = []
    cursor = None
    for _ in range(5):
        page = await server.call("model/list", {"cursor": cursor} if cursor else {})
        for row in items(page.get("data")):
            name = string(row.get("model")) or string(row.get("id"))
            if not name or row.get("hidden") is True:
                continue
            efforts = [e.get("reasoningEffort") for e in items(row.get("supportedReasoningEfforts"))]
            default = string(row.get("defaultReasoningEffort"))
            out.append(Model(
                id=name,
                label=string(row.get("displayName")) or name,
                efforts=tuple(
                    e for e in efforts if isinstance(e, str) and e not in _EXCLUDED_EFFORTS
                ),
                default_effort=default if default not in _EXCLUDED_EFFORTS else None,
                is_default=row.get("isDefault") is True,
                description=string(row.get("description")) or "",
            ))
        cursor = string(page.get("nextCursor"))
        if not cursor:
            break
    return tuple(out)
