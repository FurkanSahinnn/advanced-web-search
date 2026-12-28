"""
Provider-agnostic LLM layer (LiteLLM for APIs, agent CLIs through one seam).

Which model a role uses (first match wins):
  1. the user's override for that role,
  2. the backend pinned in Settings (``active_llm``: cloud / ollama / custom / cli),
  3. ``auto``: a cloud provider with a usable key, else the self-hosted endpoint,
     else a local Ollama model sized to the machine. ``auto`` never picks a CLI.

A pinned backend that is not usable is reported, never swapped for another one.

Failures raise ``errors.LLMError``; they are never returned as "". The only
automatic switch is to the local Ollama model, and only when the user allows
local models, Ollama really has that model, and the UI is told (``llm_warning``).

Public surface used by graph nodes:
    effective_model_map() -> {role: model_id}
    await chat(role, messages, ...) -> str
    await chat_json(role, messages, ...) -> dict | list | None
    async for tok in chat_stream(role, messages, ...): ...
    await llm_status() -> LLMStatus
"""

from __future__ import annotations

import asyncio
import contextvars
import json
import time
from contextlib import aclosing
from typing import Any, AsyncIterator, Optional

from ..config import (
    AGENT_ROLES,
    CLOUD_DEFAULTS,
    CLOUD_STRONG,
    LOCAL_CONTEXT_TOKENS,
    get_settings,
)
from ..models.schemas import LLMStatus, ModelMap
from . import agent_cli, vault
from .errors import LLMError, from_exception
from .hardware import next_local_tier, recommend_local_model
from .json_extract import extract_json
from .model_ids import format_cli, is_cli, parse_cli

# --------------------------------------------------------------------------- #
# Per-run LLM cost / token accounting
# --------------------------------------------------------------------------- #
# `run_stream` installs a fresh accumulator before driving the graph; every
# completion folds its token usage + $ estimate into it BY REFERENCE. Because
# child tasks (the researcher/verifier fan-outs, every LangGraph node) copy this
# context at creation, they all mutate the same dict — so the totals are complete
# without threading run_id through every chat() call or changing any node
# signature. Outside a tracked run (e.g. a Settings "Verify" probe) the var is
# None and recording is a silent no-op. Best-effort throughout: usage/cost are
# informational, so a provider that omits usage simply contributes 0.
_COST_CTX: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    "aws_llm_cost", default=None
)


def begin_cost_capture() -> dict:
    """Install + return a fresh per-run usage accumulator (caller keeps the ref)."""
    acc: dict = {
        "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
        "cost_usd": 0.0, "calls": 0, "by_role": {},
    }
    _COST_CTX.set(acc)
    return acc


def current_cost() -> Optional[dict]:
    """The active per-run usage accumulator, or None outside a tracked run."""
    return _COST_CTX.get()


def reset_cost_capture() -> None:
    """Detach the accumulator so out-of-run completions don't record into it."""
    _COST_CTX.set(None)


def _record_usage(resp: Any, role: str) -> None:
    """Best-effort: fold one completion's token usage + $ estimate into the run."""
    acc = _COST_CTX.get()
    if acc is None or resp is None:
        return
    try:
        usage = getattr(resp, "usage", None)
        if usage is None:
            return
        pt = int(getattr(usage, "prompt_tokens", 0) or 0)
        ct = int(getattr(usage, "completion_tokens", 0) or 0)
        tt = int(getattr(usage, "total_tokens", 0) or 0) or (pt + ct)
    except Exception:
        return
    cost = 0.0
    try:
        import litellm

        try:
            cost = float(litellm.completion_cost(completion_response=resp) or 0.0)
        except Exception:
            cost = 0.0
        if cost <= 0.0 and (pt or ct):
            model = getattr(resp, "model", None) or ""
            if model:
                cost = _cost_per_token(model, pt, ct)
    except Exception:
        cost = 0.0
    _accumulate(role, pt, ct, tt, cost)


def _cost_per_token(model: str, pt: int, ct: int) -> float:
    """Best-effort $ from token counts via litellm (0.0 on any failure)."""
    try:
        import litellm

        prompt_cost, completion_cost = litellm.cost_per_token(
            model=model, prompt_tokens=pt, completion_tokens=ct
        )
        return float(prompt_cost or 0.0) + float(completion_cost or 0.0)
    except Exception:
        return 0.0


def _accumulate(role: str, pt: int, ct: int, tt: int, cost: float) -> None:
    """Fold one completion's tokens + cost into the active accumulator."""
    acc = _COST_CTX.get()
    if acc is None:
        return
    try:
        acc["prompt_tokens"] += pt
        acc["completion_tokens"] += ct
        acc["total_tokens"] += tt
        acc["cost_usd"] += cost
        acc["calls"] += 1
        br = acc["by_role"].setdefault(role, {"tokens": 0, "cost_usd": 0.0, "calls": 0})
        br["tokens"] += tt
        br["cost_usd"] += cost
        br["calls"] += 1
    except Exception:
        pass


def _record_cli_usage(role: str, usage: agent_cli.Usage) -> None:
    """One CLI call. It costs no money: it counts against the user's subscription."""
    pt, ct = usage.input_tokens, usage.output_tokens
    _accumulate(role, pt, ct, pt + ct, 0.0)
    acc = _COST_CTX.get()
    if acc is None:
        return
    acc["subscription_calls"] = acc.get("subscription_calls", 0) + 1
    acc["subscription_tokens"] = acc.get("subscription_tokens", 0) + pt + ct
    if role in acc["by_role"]:
        acc["by_role"][role]["subscription"] = True


def _estimate_tokens(text: str) -> int:
    """Roughly how many tokens `text` is, from its letters alone.

    litellm's counter is closer, but it downloads a vocabulary when its own copy cannot
    be used, without a time limit and on the event loop.
    """
    ascii_ = sum(ch < "\x80" for ch in text)
    east_asian = sum(ch >= "\u2e80" for ch in text)
    return round(ascii_ / 4 + east_asian * 0.7 + (len(text) - ascii_ - east_asian) * 0.4)


def _record_stream_estimate(model: str, messages: list[dict], output_text: str, role: str) -> None:
    """Fallback usage for a stream whose provider sent no usage chunk.

    The streamed report is the single biggest token sink, so when no usage chunk
    arrives (some backends / the custom route, where `include_usage` is skipped)
    we estimate tokens from the prompt + streamed output so it isn't silently counted as 0. Fully best-effort; never raises.
    """
    if _COST_CTX.get() is None or not output_text:
        return
    try:
        real_model, _extra = _prepare(model)
        pt = _estimate_tokens("\n".join(str(m.get("content") or "") for m in messages))
        ct = max(1, _estimate_tokens(output_text))
        _accumulate(role, pt, ct, pt + ct, _cost_per_token(real_model, pt, ct))
    except Exception:
        return


# --------------------------------------------------------------------------- #
# Model resolution
# --------------------------------------------------------------------------- #

def local_llm_enabled() -> bool:
    """Whether the local Ollama LLM may be probed / used as a fallback.

    Reads the persisted ``use_local_llm`` toggle (set in Settings); if it has
    never been written, falls back to the process/env default
    (``AWSEARCH_USE_LOCAL_LLM``, defaulting to True). Defensive: any failure
    reading the DB falls back to the settings default rather than disabling.
    """
    try:
        from ..db import repositories  # lazy import (avoid import cycle / DB at import time)

        stored = repositories.get_setting("use_local_llm")
    except Exception:
        stored = None
    if stored is None:
        return bool(get_settings().use_local_llm)
    return bool(stored)


def _local_model_id() -> str:
    name = vault.current_local_model() or recommend_local_model()
    return f"ollama_chat/{name}"


def _custom_model_id() -> str | None:
    """The internal model id for a configured self-hosted endpoint, else None.

    Encoded as ``custom/<model>`` (NOT ``openai/<model>``) so ``_prepare`` can
    unambiguously route it to the user's ``api_base`` without colliding with a
    real OpenAI key. Returns None when the endpoint isn't fully configured.
    """
    ep = vault.current_custom_endpoint()
    if ep.get("base_url") and ep.get("model"):
        return f"custom/{ep['model']}"
    return None


def _cloud_model_id(provider: str, model: str | None) -> str:
    if not model:
        return CLOUD_DEFAULTS[provider]
    return model if model.startswith(f"{provider}/") else f"{provider}/{model}"


# The backend one run uses instead of the saved selection (a run that was resumed
# with another provider). Set inside the run's task by the runners.
_RUN_LLM: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar("aws_run_llm", default=None)


def use_run_llm(active: Optional[dict]) -> None:
    """Pin an ActiveLLM (as a dict) for this run; it then applies to every role."""
    _RUN_LLM.set({**dict.fromkeys(("provider", "model", "effort")), **active} if active else None)


def _active_llm() -> dict:
    return _RUN_LLM.get() or vault.current_active_llm()


def _default_model() -> str:
    """The base model for every role that has no override of its own.

    A pinned backend is returned even when it cannot be used right now (locked
    vault, missing endpoint, ...): ``_preflight`` then explains what is wrong,
    instead of the run quietly continuing on a model the user did not choose.
    """
    active = _active_llm()
    kind, model = active["kind"], active["model"]
    if kind == "cli":
        try:
            return format_cli(active["provider"], model, active["effort"])
        except ValueError:
            return format_cli(active["provider"])
    if kind == "ollama":
        name = (model or "").removeprefix("ollama_chat/").removeprefix("ollama/")
        return f"ollama_chat/{name}" if name else _local_model_id()
    if kind == "custom":
        name = (model or "").removeprefix("custom/") or vault.current_custom_endpoint()["model"]
        return f"custom/{name}"
    if kind == "cloud":
        return _cloud_model_id(active["provider"], model)

    # auto: cloud key -> self-hosted endpoint -> local. Same order as llm_status().
    for name in vault.available_cloud_providers():
        return CLOUD_DEFAULTS[name]
    return _custom_model_id() or _local_model_id()


_ROLE_PIN_MIGRATION = "migration:unpin_roles_v1"


def _unpin_roles_once() -> None:
    """Undo role pins written by an old bug; runs once per database.

    GET /settings used to return the effective models as if they were overrides
    and the page sent them back on Save, pinning all roles to whatever model was
    active. Six identical overrides are that signature. The marker is written in
    any case, so the same choice made on purpose later is left alone.
    """
    from ..db import repositories
    from ..db.database import run_in_tx

    if repositories.get_setting(_ROLE_PIN_MIGRATION):
        return

    def _body(conn) -> None:
        def _read(key: str) -> Any:
            row = conn.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
            return json.loads(row["value"]) if row else None

        if _read(_ROLE_PIN_MIGRATION):
            return
        stored = _read("model_map")
        if isinstance(stored, dict):
            pins = [stored.get(role) for role in AGENT_ROLES]
            if all(pins) and len(set(pins)) == 1:
                conn.execute("DELETE FROM app_settings WHERE key='model_map'")
        conn.execute(
            "INSERT OR REPLACE INTO app_settings(key, value) VALUES(?, 'true')",
            (_ROLE_PIN_MIGRATION,),
        )

    run_in_tx(_body)


def role_overrides() -> dict[str, str]:
    """The role -> model overrides the user saved (roles without one are absent)."""
    try:
        from ..db import repositories

        _unpin_roles_once()
        data = repositories.get_setting("model_map")
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    return {k: v for k, v in data.items() if k in AGENT_ROLES and isinstance(v, str) and v}


def effective_model_map() -> dict[str, str]:
    base = _default_model()
    overrides = {} if _RUN_LLM.get() else role_overrides()
    return {role: overrides.get(role) or base for role in AGENT_ROLES}


def resolve(role_or_model: str) -> str:
    """Map an agent role to a concrete model id (pass-through if already a model id)."""
    if role_or_model in AGENT_ROLES:
        return effective_model_map()[role_or_model]
    return role_or_model


def escalate(role: str) -> str:
    """A STRONGER model id for ``role`` (for re-checking a contested claim).

    The result is a raw model id that callers pass straight into ``chat``/
    ``chat_json`` (``resolve`` is pass-through for raw ids). Local models only go
    up a tier that fits in RAM. A cloud model is only swapped when it is the
    provider's cheap default: for a model the user picked we do not know what
    "stronger" is, and Opus -> Sonnet would be a downgrade. A CLI model goes up
    within the same CLI when its strength is known (see ``agent_cli.presets``).
    Returns the CURRENT id when there is nothing stronger, so callers can cheaply
    detect a no-op. Never raises.
    """
    try:
        current = resolve(role)
    except Exception:
        return role
    try:
        if is_cli(current):
            cli = parse_cli(current)
            better = agent_cli.stronger(cli) if cli else None
            return format_cli(better.cli, better.model, better.effort) if better else current
        if _is_ollama(current):
            name = current.rsplit("/", 1)[-1]
            stronger = next_local_tier(name, ram_clamped=True)
            return current if stronger == name else f"ollama_chat/{stronger}"
        prov = _provider_of(current)
        if prov and current == CLOUD_DEFAULTS.get(prov) and vault.effective_cloud_key(prov):
            return CLOUD_STRONG.get(prov) or current
        return current
    except Exception:
        return current


def _is_ollama(model: str) -> bool:
    return model.startswith("ollama")


def _provider_of(model: str) -> str | None:
    """The cloud provider name a litellm model id belongs to, else None."""
    head = model.split("/", 1)[0]
    return head if head in vault.CLOUD_ENV else None


def provider_label(model: str) -> str:
    """The provider name shown in errors and test results, for any model id."""
    if is_cli(model):
        cli = parse_cli(model)
        return cli.cli if cli else "cli"
    if _is_ollama(model):
        return "ollama"
    return model.split("/", 1)[0] if "/" in model else ""


def _preflight(model: str, *, exact: bool = False) -> None:
    """Raise when a model cannot work as configured, before any request is made."""
    prov = _provider_of(model)
    if prov and not vault.effective_cloud_key(prov):
        raise LLMError(
            "auth",
            f"The {prov} API key is locked. Unlock the key vault in Settings."
            if vault.key_is_locked(prov)
            else f"No API key is set for {prov}. Add one in Settings.",
            provider=prov,
        )
    if model.startswith("custom/"):
        if not vault.current_custom_endpoint()["base_url"] or model == "custom/":
            raise LLMError(
                "unavailable",
                "The self-hosted endpoint needs a URL and a model name. Set them in Settings.",
                provider="custom",
            )
    elif _is_ollama(model) and not local_llm_enabled():
        # Reached only as the last resort of `auto`; an explicit choice of a local
        # model (pin or role override) is the user's own and is honoured.
        explicit = (exact or _active_llm()["kind"] == "ollama"
                    or model in role_overrides().values())
        if not explicit:
            raise LLMError("unavailable", _no_model_message(), provider="ollama")


def _no_model_message() -> str:
    if any(vault.key_is_locked(p) for p in vault.cloud_providers_with_keys()):
        return "No model is available: the key vault is locked. Unlock it in Settings."
    return "No model is configured. Choose a model provider in Settings."


def _prepare(model: str) -> tuple[str, dict[str, Any]]:
    """Resolve an internal model id to the real litellm id + per-call kwargs.

    Threads the right endpoint/credential WITHOUT mutating the process
    environment (so ``get_settings()``'s lru_cache and litellm's own env reads
    stay clean):
      * ``custom/<model>``  -> ``openai/<model>`` + self-hosted api_base/api_key
      * ``ollama*``         -> the (DB-overridable) Ollama api_base
      * cloud ids           -> explicit api_key from the vault when one is stored
        (else left to litellm's own environment-key resolution)
    """
    kwargs: dict[str, Any] = {}
    if model.startswith("custom/"):
        ep = vault.current_custom_endpoint()
        kwargs["api_base"] = ep.get("base_url") or ""
        kwargs["api_key"] = vault.effective_custom_key() or "sk-noauth"
        return "openai/" + model[len("custom/"):], kwargs
    if _is_ollama(model):
        kwargs["api_base"] = vault.current_ollama_base_url()
        return model, kwargs
    prov = _provider_of(model)
    if prov:
        key = vault.effective_cloud_key(prov)
        if key:
            kwargs["api_key"] = key
    return model, kwargs


# --------------------------------------------------------------------------- #
# Completions
# --------------------------------------------------------------------------- #

# Request parameters some models/servers refuse; dropped after the first refusal.
# (litellm's drop_params only covers models it already knows about.)
_OPTIONAL_PARAMS = ("temperature", "response_format", "stream_options")
_REJECTED_PARAMS: set[tuple[str, str]] = set()

# A reasoning model thinks inside max_tokens, so callers' limits (which mean
# "length of the answer") get at least this much on top.
_REASONING_HEADROOM = 4096

# A per-minute limit is worth waiting out; anything longer is reported.
_MAX_RATE_LIMIT_WAIT = 60.0

_sleep = asyncio.sleep  # test seam


async def _acompletion(model: str, messages: list[dict], **kw: Any):
    import litellm

    litellm.drop_params = True  # silently drop unsupported params per provider
    litellm.suppress_debug_info = True
    real_model, extra = _prepare(model)
    return await litellm.acompletion(model=real_model, messages=messages, **extra, **kw)


def _timeouts(model: str) -> tuple[float, float, float]:
    """(whole request, first streamed chunk, gap between chunks) in seconds.

    Local models may first be loaded from disk and then read a long prompt on a
    CPU, so they get far more time than a cloud API.
    """
    if _is_ollama(model) or model.startswith("custom/"):
        return 1800.0, 900.0, 300.0
    return 600.0, 300.0, 120.0


def _output_budget(model: str, wanted: int) -> int:
    """``wanted`` answer tokens as a ``max_tokens`` value for this model."""
    if model.startswith("custom/"):
        return wanted  # servers such as vLLM reject prompt + max_tokens > context
    import litellm

    info = litellm.model_cost.get(model) or litellm.model_cost.get(model.split("/", 1)[-1]) or {}
    # An id litellm does not know is most likely a newer, i.e. reasoning, model.
    budget = wanted
    if info.get("supports_reasoning") or not info:
        budget += max(_REASONING_HEADROOM, wanted)
    cap = info.get("max_output_tokens")
    return min(budget, cap) if isinstance(cap, int) and cap > 0 else budget


def _request_params(
    model: str, *, temperature: float, max_tokens: int | None,
    json_mode: bool = False, stream: bool = False,
) -> dict[str, Any]:
    kw: dict[str, Any] = {"temperature": temperature}
    if max_tokens:
        kw["max_tokens"] = _output_budget(model, max_tokens)
    if _is_ollama(model):
        kw["num_ctx"] = LOCAL_CONTEXT_TOKENS  # the default drops the start of long prompts
    if json_mode:
        kw["response_format"] = {"type": "json_object"}
    if stream:
        kw["stream"] = True
        # Ask for a final usage chunk. A self-hosted server may 400 on it, so the
        # custom route relies on the token-count estimate instead.
        if not model.startswith("custom/"):
            kw["stream_options"] = {"include_usage": True}
    return kw


def _to_error(exc: BaseException, model: str) -> LLMError:
    """Convert a provider exception, adding what the user can do about it."""
    label = provider_label(model)
    err = from_exception(exc, provider=label, secrets=(_prepare(model)[1].get("api_key"),))
    hint = None
    if label == "ollama" and err.kind == "unavailable":
        hint = (
            f"Ollama is not reachable at {vault.current_ollama_base_url()}. "
            "Start it or choose another model provider in Settings."
        )
        if any(vault.key_is_locked(p) for p in vault.cloud_providers_with_keys()):
            hint += " Stored cloud keys are locked; unlock the key vault to use them."
    elif label == "ollama" and err.kind == "not_installed":
        name = model.split("/", 1)[-1]
        hint = f"The local model {name} is not installed. Run: ollama pull {name}"
    elif label == "custom" and err.kind == "unavailable":
        hint = f"The self-hosted endpoint at {vault.current_custom_endpoint()['base_url']} is not reachable."
    if hint is None:
        return err
    return LLMError(
        err.kind, hint, provider=label, resets_at=err.resets_at,
        retryable=err.retryable, retry_after=err.retry_after,
    )


def _rejected_param(exc: BaseException, sent: dict[str, Any]) -> str | None:
    """The optional parameter a 400 complains about, if any."""
    if getattr(exc, "status_code", None) not in (400, 422):
        return None
    text = str(exc).lower()
    return next((p for p in _OPTIONAL_PARAMS if p in sent and p in text), None)


def _backoff(err: LLMError, attempt: int) -> float | None:
    """Seconds to wait before retry number ``attempt`` (from 0), None to give up."""
    if not err.retryable:
        return None
    if err.kind == "rate_limit":
        delay = err.retry_after if err.retry_after is not None else 2.0 * 3 ** attempt
        return delay + 0.5 if attempt < 3 and delay <= _MAX_RATE_LIMIT_WAIT else None
    return (1.0, 3.0)[attempt] if attempt < 2 else None


async def _request(model: str, messages: list[dict], params: dict[str, Any]) -> Any:
    """One litellm call with a time limit; adapts to refused optional parameters."""
    total, first, _ = _timeouts(model)
    limit = first if params.get("stream") else total
    while True:
        sent = {k: v for k, v in params.items() if (model, k) not in _REJECTED_PARAMS}
        try:
            async with asyncio.timeout(limit):
                # Retries are ours (see _backoff); the SDKs' own would multiply them.
                return await _acompletion(
                    model, messages, timeout=limit, max_retries=0, **sent
                )
        except Exception as exc:
            if (name := _rejected_param(exc, sent)) is None:
                raise _to_error(exc, model) from exc
            _REJECTED_PARAMS.add((model, name))


async def _complete(model: str, messages: list[dict], *, role: str, **opts: Any) -> str:
    """A whole completion from exactly this model, retrying transient failures."""
    params = _request_params(model, **opts)
    attempt = 0
    while True:
        try:
            resp = await _request(model, messages, params)
        except LLMError as err:
            if (delay := _backoff(err, attempt)) is None:
                raise
            attempt += 1
            await _sleep(delay)
            continue
        _record_usage(resp, role)
        try:
            return resp.choices[0].message.content or ""
        except (AttributeError, IndexError) as exc:
            raise LLMError(
                "server", "The provider returned a malformed response.",
                provider=provider_label(model),
            ) from exc


async def _stream(model: str, messages: list[dict], *, role: str, **opts: Any) -> AsyncIterator[str]:
    """Tokens from exactly this model; retries only while nothing was yielded."""
    params = _request_params(model, stream=True, **opts)
    _, first, gap = _timeouts(model)
    attempt = 0
    while True:
        out: list[str] = []
        saw_usage = False
        stream = None
        try:
            stream = await _request(model, messages, params)
            chunks = aiter(stream)
            limit = first
            while True:
                try:
                    async with asyncio.timeout(limit):
                        chunk = await anext(chunks)
                except StopAsyncIteration:
                    break
                except Exception as exc:
                    raise _to_error(exc, model) from exc
                limit = gap
                if getattr(chunk, "usage", None) is not None:
                    _record_usage(chunk, role)  # final usage chunk (empty choices)
                    saw_usage = True
                try:
                    tok = chunk.choices[0].delta.content
                except (AttributeError, IndexError):
                    tok = None
                if tok:
                    out.append(tok)
                    yield tok
            if not saw_usage and out:
                _record_stream_estimate(model, messages, "".join(out), role)
            return
        except LLMError as err:
            if out:
                # The provider bills what it already produced.
                if not saw_usage:
                    _record_stream_estimate(model, messages, "".join(out), role)
                raise
            if (delay := _backoff(err, attempt)) is None:
                raise
        finally:
            close = getattr(stream, "aclose", None)
            if close is not None:
                try:
                    await close()
                except Exception:
                    pass
        attempt += 1
        await _sleep(delay)


async def _cli_stream(
    model: str, messages: list[dict], *, role: str, json_mode: bool = False,
) -> AsyncIterator[str]:
    """THE dispatch point for agent CLIs: every ``cli/...`` call ends up here.

    Yields text as it arrives, raises LLMError on failure and never switches to
    another model. ``temperature``/``max_tokens`` have no CLI equivalent and are
    not passed on.
    """
    cli = parse_cli(model)
    if cli is None:
        raise LLMError("bad_request", f"Invalid CLI model id: {model}", provider="cli")
    usage = agent_cli.Usage()

    def _note(value: agent_cli.Usage) -> None:
        nonlocal usage
        usage = value

    answered = False
    try:
        # aclosing: a caller that stops early must not leave the process running.
        async with aclosing(
            agent_cli.stream(cli, messages, json_mode=json_mode, on_usage=_note)
        ) as chunks:
            async for text in chunks:
                answered = True
                yield text
    finally:
        # A call that failed halfway used up quota as well.
        if answered or usage != agent_cli.Usage():
            _record_cli_usage(role, usage)


async def _fallback_model(model: str, err: LLMError) -> str | None:
    """The local model to use after ``err``, or None when a switch is not allowed."""
    if err.kind == "bad_request" or not local_llm_enabled():
        return None
    local = _local_model_id()
    if local == model:
        return None
    name = local.split("/", 1)[-1]
    installed = await ollama_models()
    return local if name in installed or f"{name}:latest" in installed else None


def _announce_fallback(err: LLMError, local: str) -> None:
    from ..graph.events import warn_llm  # lazy: the graph package imports this module

    warn_llm(err, note=f"Using the local model {local.split('/', 1)[-1]} instead.")


async def chat(
    role: str,
    messages: list[dict],
    *,
    temperature: float = 0.3,
    max_tokens: Optional[int] = None,
    json_mode: bool = False,
    exact: bool = False,
) -> str:
    """The model's answer. Raises LLMError when no answer could be obtained.

    ``exact`` rules out the switch to the local model: for callers to whom it matters
    who answered, such as a second opinion.
    """
    model = resolve(role)
    if is_cli(model):
        return "".join(
            [t async for t in _cli_stream(model, messages, role=role, json_mode=json_mode)]
        )
    _preflight(model, exact=exact)
    opts = {"temperature": temperature, "max_tokens": max_tokens, "json_mode": json_mode}
    try:
        return await _complete(model, messages, role=role, **opts)
    except LLMError as err:
        local = None if exact else await _fallback_model(model, err)
        if local is None:
            raise
        _announce_fallback(err, local)
        try:
            return await _complete(local, messages, role=role, **opts)
        except LLMError as second:
            raise err from second


async def chat_stream(
    role: str,
    messages: list[dict],
    *,
    temperature: float = 0.3,
    max_tokens: Optional[int] = None,
) -> AsyncIterator[str]:
    """Stream the answer. Raises LLMError, possibly after some text was yielded.

    Text that was already yielded is never repeated by this function: a caller
    that retries after a partial answer has to discard what it received (the
    synthesizer tells the UI with ``report_reset``).
    """
    model = resolve(role)
    if is_cli(model):
        async with aclosing(_cli_stream(model, messages, role=role)) as chunks:
            async for tok in chunks:
                yield tok
        return
    _preflight(model)
    opts = {"temperature": temperature, "max_tokens": max_tokens}
    started = False
    try:
        async for tok in _stream(model, messages, role=role, **opts):
            started = True
            yield tok
        return
    except LLMError as err:
        local = None if started else await _fallback_model(model, err)
        if local is None:
            raise
        failure = err
    _announce_fallback(failure, local)
    try:
        async for tok in _stream(local, messages, role=role, **opts):
            started = True
            yield tok
    except LLMError as second:
        if started:
            raise
        raise failure from second


async def chat_json(
    role: str,
    messages: list[dict],
    *,
    temperature: float = 0.2,
    max_tokens: Optional[int] = None,
    retries: int = 2,
    exact: bool = False,
) -> Any:
    """Chat and parse a JSON object/array. None if unparseable after ``retries``.

    Raises LLMError when the call itself fails.
    """
    msgs = list(messages)
    for _ in range(retries):
        text = await chat(role, msgs, temperature=temperature, max_tokens=max_tokens,
                          json_mode=True, exact=exact)
        data = extract_json(text)
        if data is not None:
            return data
        msgs = messages + [{
            "role": "user",
            "content": "Return ONLY valid JSON. No prose, no code fences.",
        }]
    return None


# --------------------------------------------------------------------------- #
# Status / introspection
# --------------------------------------------------------------------------- #

_OLLAMA_PROBE: dict = {"t": -1e9, "models": []}
_OLLAMA_TTL = 10.0  # seconds; cache so back-to-back /settings loads don't re-probe


async def ollama_models() -> list[str]:
    """Fast, cached probe of the local Ollama server's models.

    Runs on EVERY GET /settings (and the no-model banner), so it must be quick:
    a SINGLE attempt with a short timeout (no retry/backoff), and the result —
    including a negative one — is cached for a few seconds so back-to-back
    settings loads are instant. When Ollama isn't running (cloud-only setups)
    we return [] fast instead of blocking the page.
    """
    from ..utils.http import get_client

    # When the user has disabled local LLM, do ZERO network work: no probe at
    # all (this is what removes the ~1s delay on the Settings page) and the
    # status layer then derives "cloud"/"none" with no local fallback.
    if not local_llm_enabled():
        return []

    now = time.monotonic()
    if now - _OLLAMA_PROBE["t"] < _OLLAMA_TTL:
        return list(_OLLAMA_PROBE["models"])

    base = vault.current_ollama_base_url().rstrip("/")
    models: list[str] = []
    try:
        client = await get_client()
        resp = await client.get(f"{base}/api/tags", timeout=0.8)
        resp.raise_for_status()
        data = resp.json()
        raw = data.get("models") if isinstance(data, dict) else None
        models = [m.get("name", "") for m in (raw or []) if m.get("name")]
    except Exception:
        models = []
    _OLLAMA_PROBE["t"] = now
    _OLLAMA_PROBE["models"] = models
    return list(models)


def _routing(providers: list[str], models: list[str]) -> tuple[str, str | None, str | None]:
    """(mode, provider, problem) of the default model; mirrors ``_default_model``.

    mode is "none" when that model cannot be used; ``problem`` then says why.
    """
    active = _active_llm()
    kind, prov = active["kind"], active["provider"]
    custom = vault.current_custom_endpoint()
    if kind == "cli":
        # Still "cli" when it cannot run: only a probe knows, and none is made here.
        problem = agent_cli.status.known_problem(prov)
        return "cli", prov, f"cli_{problem}" if problem else None
    if kind == "cloud":
        if prov in providers:
            return "cloud", prov, None
        return "none", prov, "vault_locked" if vault.key_is_locked(prov) else "no_key"
    if kind == "custom":
        if custom["base_url"] and (active["model"] or custom["model"]):
            return "custom", "custom", None
        return "none", "custom", "endpoint_not_configured"
    if kind == "ollama":
        return ("local", "ollama", None) if models else ("none", "ollama", "ollama_unavailable")

    locked = "vault_locked" if any(
        vault.key_is_locked(p) for p in vault.cloud_providers_with_keys()
    ) else None
    if providers:
        return "cloud", providers[0], None
    if custom["base_url"] and custom["model"]:
        return "custom", "custom", locked
    if models:
        return "local", "ollama", locked
    return "none", None, locked


async def llm_status() -> LLMStatus:
    providers = vault.available_cloud_providers()
    models = await ollama_models()
    mode, provider, note = _routing(providers, models)
    return LLMStatus(
        mode=mode,
        active_provider=provider,
        note=note,
        default_model=_default_model(),
        effective_models=ModelMap(**effective_model_map()),
        cloud_providers=providers,
        ollama_available=bool(models),
        ollama_models=models,
    )


# --------------------------------------------------------------------------- #
# Credential / endpoint validation (the Settings "Verify" / "Test" buttons)
# --------------------------------------------------------------------------- #

# Reasoning models spend tokens before the first visible one.
_PROBE_MAX_TOKENS = 1024
_CLI_PROBE_TIMEOUT = 90.0
_PROBE_MESSAGES = [{"role": "user", "content": "Reply with the single word OK."}]


def _probe_result(started: float, *, sample: str = "", error: str | None = None,
                  kind: str | None = None) -> dict:
    return {
        "ok": error is None,
        "latency_ms": int((time.monotonic() - started) * 1000),
        "sample": sample.strip()[:40],
        "error": error,
        "kind": kind,
    }


async def _probe(real_model: str, extra: dict[str, Any], *, timeout: float = 60.0) -> dict:
    """One tiny live completion; reports ok/latency/error without ever raising."""
    import litellm

    litellm.drop_params = True
    litellm.suppress_debug_info = True
    started = time.monotonic()
    try:
        async with asyncio.timeout(timeout):
            resp = await litellm.acompletion(
                model=real_model,
                messages=_PROBE_MESSAGES,
                max_tokens=_PROBE_MAX_TOKENS,
                timeout=timeout,
                max_retries=0,
                **extra,
            )
        msg = resp.choices[0].message
        # A model that used the whole budget to think still proves it works.
        sample = (msg.content or getattr(msg, "reasoning_content", None) or "").strip()
    except Exception as exc:
        err = from_exception(
            exc, provider=provider_label(real_model), secrets=(extra.get("api_key"),)
        )
        return _probe_result(started, error=err.message, kind=err.kind)
    if not sample:
        return _probe_result(started, error="The model returned an empty response.", kind="unknown")
    return _probe_result(started, sample=sample)


async def probe_model(role_or_model: str) -> dict:
    """Live test of a role's model or an exact model id; never falls back."""
    started = time.monotonic()
    model = resolve(role_or_model)
    try:
        if is_cli(model):
            async with asyncio.timeout(_CLI_PROBE_TIMEOUT):
                chunks = _cli_stream(model, _PROBE_MESSAGES, role=role_or_model)
                text = "".join([t async for t in chunks])
            if not text.strip():
                raise LLMError("unknown", "The model returned an empty response.")
            return _probe_result(started, sample=text)
        _preflight(model)
    except LLMError as err:
        return _probe_result(started, error=err.message, kind=err.kind)
    except TimeoutError:
        error = f"{provider_label(model)} did not answer in {_CLI_PROBE_TIMEOUT:g} seconds."
        return _probe_result(started, error=error, kind="timeout")
    real_model, extra = _prepare(model)
    local = _is_ollama(model) or model.startswith("custom/")
    result = await _probe(real_model, extra, timeout=180.0 if local else 60.0)
    if result["kind"] in ("unavailable", "not_installed") and local:
        # Say which server/model it was instead of the raw socket error.
        result["error"] = _to_error(LLMError(result["kind"]), model).message
    return result


async def validate_key(provider: str, key: str) -> dict:
    """Make a tiny live call with a candidate cloud key (does NOT store it)."""
    model = CLOUD_DEFAULTS.get(provider)
    if not model:
        return _probe_result(time.monotonic(), error=f"unknown provider: {provider}", kind="bad_request")
    if not key:
        return _probe_result(time.monotonic(), error="empty key", kind="auth")
    return await _probe(model, {"api_key": key})


async def test_endpoint(base_url: str, model: str, api_key: str | None = None) -> dict:
    """Live test of a self-hosted OpenAI-compatible endpoint (does NOT store)."""
    if not base_url or not model:
        return _probe_result(time.monotonic(), error="base_url and model required", kind="bad_request")
    extra = {"api_base": base_url, "api_key": api_key or "sk-noauth"}
    return await _probe("openai/" + model, extra, timeout=180.0)
