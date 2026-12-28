"""
The LLM layer itself, with litellm faked at ``acompletion``.

Everything above that boundary is real: model resolution, credentials, timeouts,
retries, the local fallback, streaming, JSON handling and usage accounting.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS

import litellm
import pytest

from advanced_web_search.config import AGENT_ROLES, CLOUD_DEFAULTS, CLOUD_STRONG
from advanced_web_search.db import repositories
from advanced_web_search.graph import events
from advanced_web_search.llm import provider, vault
from advanced_web_search.llm.errors import LLMError

# conftest replaces these with fakes for the graph tests; keep the originals.
_REAL = {name: getattr(provider, name) for name in ("chat", "chat_json", "chat_stream")}

MSGS = [{"role": "user", "content": "hi"}]
CLOUD = CLOUD_DEFAULTS["openai"]


def reply(text, *, usage=(3, 5)):
    return NS(
        choices=[NS(message=NS(content=text), finish_reason="stop")], model="m",
        usage=NS(prompt_tokens=usage[0], completion_tokens=usage[1], total_tokens=sum(usage)),
    )


def chunk(text=None, usage=None):
    out = NS(choices=[NS(delta=NS(content=text))] if usage is None else [])
    if usage is not None:
        out.usage = NS(prompt_tokens=usage[0], completion_tokens=usage[1], total_tokens=sum(usage))
    return out


class Stream:
    """An async stream that yields items and raises the exceptions among them."""

    def __init__(self, *items):
        self.items, self.closed = list(items), False

    def __aiter__(self):
        return self

    async def __anext__(self):
        if not self.items:
            raise StopAsyncIteration
        item = self.items.pop(0)
        if isinstance(item, BaseException):
            raise item
        if item == "hang":
            await asyncio.sleep(60)
        return chunk(item) if isinstance(item, str) else item

    async def aclose(self):
        self.closed = True


def err(cls, message="nope", **kw):
    return cls(message=message, llm_provider="x", model="m", **kw)


class FakeLLM:
    """Scripted ``litellm.acompletion``: one entry per expected request."""

    def __init__(self):
        self.script: list = []
        self.calls: list[dict] = []

    async def __call__(self, **kw):
        self.calls.append(kw)
        step = self.script.pop(0)
        if callable(step):
            step = step(kw)
        if isinstance(step, BaseException):
            raise step
        if step == "hang":
            await asyncio.sleep(60)
        return reply(step) if isinstance(step, str) else step

    @property
    def models(self):
        return [c["model"] for c in self.calls]


@pytest.fixture
def llm(fresh_env, monkeypatch):
    for env in (*vault.CLOUD_ENV.values(), "GOOGLE_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    vault.lock()
    for name, fn in _REAL.items():
        monkeypatch.setattr(provider, name, fn)
    fake = FakeLLM()
    monkeypatch.setattr(litellm, "acompletion", fake)

    fake.slept = []

    async def _sleep(seconds):
        fake.slept.append(seconds)

    monkeypatch.setattr(provider, "_sleep", _sleep)
    monkeypatch.setattr(provider, "_REJECTED_PARAMS", set())

    fake.installed = []

    async def _models():
        return list(fake.installed) if provider.local_llm_enabled() else []

    monkeypatch.setattr(provider, "ollama_models", _models)

    fake.frames = []
    monkeypatch.setattr(events, "_write", fake.frames.append)
    yield fake
    vault.lock()
    provider.reset_cost_capture()
    events.end_run()


@pytest.fixture
def openai(llm, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key-123456")
    return llm


async def collect(*args, **kw):
    """(tokens, error) of a chat_stream call."""
    out = []
    try:
        async for tok in provider.chat_stream(*args, **kw):
            out.append(tok)
    except LLMError as exc:
        return out, exc
    return out, None


# --------------------------------------------------------------------------- #
# chat
# --------------------------------------------------------------------------- #

async def test_chat_returns_the_answer_and_records_usage(openai):
    openai.script = ["hello"]
    acc = provider.begin_cost_capture()
    assert await provider.chat("planner", MSGS) == "hello"
    assert acc["total_tokens"] == 8 and acc["by_role"]["planner"]["calls"] == 1
    call = openai.calls[0]
    assert call["model"] == CLOUD and call["api_key"] == "sk-test-key-123456"
    assert call["timeout"] > 0
    assert call["max_retries"] == 0  # the SDKs must not retry underneath ours


async def test_auth_failure_raises_instead_of_returning_nothing(openai):
    openai.script = [err(litellm.AuthenticationError, "Incorrect API key: sk-test-key-123456")]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "auth" and info.value.provider == "openai"
    assert "sk-test" not in info.value.message
    assert len(openai.calls) == 1


async def test_missing_key_is_reported_without_a_request(llm):
    with pytest.raises(LLMError) as info:
        await provider.chat("openai/gpt-x", MSGS)
    assert info.value.kind == "auth" and "openai" in info.value.message
    assert llm.calls == []


async def test_transient_failures_are_retried(openai):
    openai.script = [
        err(litellm.InternalServerError), err(litellm.RateLimitError, "try again in 7s"), "ok",
    ]
    assert await provider.chat("planner", MSGS) == "ok"
    assert openai.slept == [1.0, 7.5]


@pytest.mark.parametrize("message, requests", [
    ("slow down", 4),                               # no hint: a few growing waits
    ("Please try again in 2h30m0s", 1),             # too long to sit out
    ("You exceeded your current quota", 1),         # waiting does not help
])
async def test_rate_limit_ends_as_a_blocking_error(openai, message, requests):
    openai.script = [err(litellm.RateLimitError, message) for _ in range(requests)]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "rate_limit" and info.value.blocking
    assert len(openai.calls) == requests
    assert bool(info.value.resets_at) == ("try again" in message)


async def test_a_silent_provider_times_out(openai, monkeypatch):
    monkeypatch.setattr(provider, "_timeouts", lambda model: (0.05, 0.05, 0.05))
    openai.script = ["hang"]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "timeout" and not info.value.blocking


def test_local_models_get_more_time_than_cloud_apis():
    cloud = provider._timeouts("openai/gpt-x")
    for model in ("ollama_chat/x", "custom/x"):
        assert all(a > b for a, b in zip(provider._timeouts(model), cloud))


async def test_a_refused_optional_parameter_is_dropped_and_remembered(openai):
    def _strict(kw):
        if "temperature" in kw:
            return litellm.BadRequestError("`temperature` is not supported", "m", "openai")
        return "ok"

    openai.script = [_strict] * 3
    assert await provider.chat("planner", MSGS) == "ok"
    assert await provider.chat("planner", MSGS) == "ok"
    assert ["temperature" in c for c in openai.calls] == [True, False, False]


async def test_malformed_response(openai):
    openai.script = [NS(choices=[], usage=None)]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "server"


def test_output_budget_leaves_room_for_reasoning(monkeypatch):
    monkeypatch.setattr(litellm, "model_cost", {
        "plain": {"max_output_tokens": 8192},
        "thinker": {"supports_reasoning": True, "max_output_tokens": 65536},
        "small-thinker": {"supports_reasoning": True, "max_output_tokens": 8192},
    })
    budget = provider._output_budget
    assert budget("openai/plain", 400) == 400
    assert budget("openai/plain", 10_000) == 8192
    assert budget("openai/thinker", 400) >= 4000
    assert budget("openai/thinker", 8000) >= 16_000
    assert budget("openai/small-thinker", 8000) == 8192
    assert budget("openai/brand-new", 400) >= 4000
    assert budget("custom/anything", 400) == 400


# --------------------------------------------------------------------------- #
# The local fallback
# --------------------------------------------------------------------------- #

async def test_fallback_to_an_installed_local_model_is_announced(openai):
    vault.set_local_model("qwen3:4b")
    openai.installed = ["qwen3:4b"]
    openai.script = [err(litellm.AuthenticationError, "bad key"), "local answer"] * 2
    events.begin_run(7)
    assert await provider.chat("planner", MSGS) == "local answer"
    assert await provider.chat("planner", MSGS) == "local answer"
    assert openai.models == [CLOUD, "ollama_chat/qwen3:4b"] * 2
    # one warning per run and cause, however many calls hit it
    assert len(openai.frames) == 1
    frame = openai.frames[0]
    assert (frame["type"], frame["run_id"]) == ("llm_warning", 7)
    assert frame["data"]["kind"] == "auth" and frame["data"]["provider"] == "openai"
    assert "qwen3:4b" in frame["data"]["message"]


@pytest.mark.parametrize("installed, allowed", [([], True), (["other"], True), (["qwen3:4b"], False)])
async def test_no_fallback_unless_allowed_and_installed(openai, installed, allowed):
    vault.set_local_model("qwen3:4b")
    repositories.set_setting("use_local_llm", allowed)
    openai.installed = installed
    openai.script = [err(litellm.AuthenticationError)]
    with pytest.raises(LLMError):
        await provider.chat("planner", MSGS)
    assert openai.models == [CLOUD]


async def test_a_rejected_request_does_not_fall_back(openai):
    vault.set_local_model("qwen3:4b")
    openai.installed = ["qwen3:4b"]
    openai.script = [err(litellm.ContextWindowExceededError, "too long")]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "bad_request"


async def test_the_original_error_survives_a_failing_fallback(openai):
    vault.set_local_model("qwen3:4b")
    openai.installed = ["qwen3:4b"]
    openai.script = [err(litellm.AuthenticationError), err(litellm.NotFoundError, "gone")]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "auth"


async def test_local_failures_say_what_to_do(llm):
    vault.set_active_llm("ollama", None, "qwen3:4b")
    llm.script = [err(litellm.NotFoundError, "model 'qwen3:4b' not found")]
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "not_installed" and "ollama pull qwen3:4b" in info.value.message

    llm.script = [err(litellm.APIConnectionError, "Cannot connect to host")] * 3
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "unavailable" and "Ollama" in info.value.message


async def test_auto_without_any_backend_explains_itself(llm):
    repositories.set_setting("use_local_llm", False)
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.blocking and "Settings" in info.value.message
    assert llm.calls == []


# --------------------------------------------------------------------------- #
# chat_stream
# --------------------------------------------------------------------------- #

async def test_stream_yields_tokens_and_records_usage(openai):
    stream = Stream("a", chunk(None), "b", chunk(usage=(10, 2)))
    openai.script = [stream]
    acc = provider.begin_cost_capture()
    assert await collect("synthesizer", MSGS) == (["a", "b"], None)
    assert acc["total_tokens"] == 12 and acc["calls"] == 1
    assert openai.calls[0]["stream"] is True and stream.closed


@pytest.mark.parametrize("text, tokens", [  # counted with a real tokenizer
    ("Sick days fell by 39% and voluntary resignations fell by 51%.", 17),
    ("Hastalık izinleri %39, gönüllü işten ayrılmalar ise %51 azaldı.", 23),
    ("四天工作制的试点结果显示，员工的病假天数减少了百分之三十九。", 23),
    ("Четырёхдневная рабочая неделя снижает выгорание сотрудников.", 19),
])
def test_tokens_are_estimated_without_a_tokenizer(text, tokens):
    assert tokens / 2 < provider._estimate_tokens(text) < tokens * 2


async def test_stream_without_usage_is_estimated(openai, monkeypatch):
    def _no(*_, **__):
        raise AssertionError("the tokenizer may download its vocabulary")

    monkeypatch.setattr(litellm, "token_counter", _no)
    openai.script = [Stream("some text")]
    acc = provider.begin_cost_capture()
    await collect("synthesizer", MSGS)
    assert acc["calls"] == 1 and acc["completion_tokens"] > 0


async def test_stream_failure_before_the_first_token_is_retried(openai):
    openai.script = [
        err(litellm.InternalServerError), Stream(err(litellm.ServiceUnavailableError)), Stream("ok"),
    ]
    assert await collect("synthesizer", MSGS) == (["ok"], None)


async def test_stream_failure_after_partial_output_raises_and_repeats_nothing(openai):
    vault.set_local_model("qwen3:4b")
    openai.installed = ["qwen3:4b"]
    stream = Stream("half", err(litellm.InternalServerError, "boom"))
    openai.script = [stream]
    tokens, exc = await collect("synthesizer", MSGS)
    assert tokens == ["half"] and exc.kind == "server"
    assert len(openai.calls) == 1 and stream.closed


async def test_stream_falls_back_before_the_first_token(openai):
    vault.set_local_model("qwen3:4b")
    openai.installed = ["qwen3:4b"]
    openai.script = [err(litellm.AuthenticationError), Stream("local")]
    events.begin_run(1)
    assert await collect("synthesizer", MSGS) == (["local"], None)
    assert [f["type"] for f in openai.frames] == ["llm_warning"]


async def test_stream_that_goes_quiet_times_out(openai, monkeypatch):
    monkeypatch.setattr(provider, "_timeouts", lambda model: (5, 5, 0.05))
    openai.script = [Stream("a", "hang")]
    tokens, exc = await collect("synthesizer", MSGS)
    assert tokens == ["a"] and exc.kind == "timeout"


async def test_closing_the_stream_early_closes_the_connection(openai):
    stream = Stream("a", "b")
    openai.script = [stream]
    gen = provider.chat_stream("synthesizer", MSGS)
    assert await anext(gen) == "a"
    await gen.aclose()
    # chat_stream delegates to an inner generator; let its finalizer run
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert stream.closed


# --------------------------------------------------------------------------- #
# chat_json
# --------------------------------------------------------------------------- #

async def test_chat_json_reads_wrapped_json(openai):
    openai.script = ['<think>x</think>Here:\n```json\n{"a": 1}\n```']
    assert await provider.chat_json("planner", MSGS) == {"a": 1}
    assert openai.calls[0]["response_format"] == {"type": "json_object"}


async def test_chat_json_asks_again_then_gives_up(openai):
    openai.script = ["sorry", '{"a": 1}']
    assert await provider.chat_json("planner", MSGS) == {"a": 1}
    assert "ONLY valid JSON" in openai.calls[1]["messages"][-1]["content"]
    openai.script = ["sorry", "still no"]
    assert await provider.chat_json("planner", MSGS) is None


async def test_chat_json_raises_when_the_call_fails(openai):
    openai.script = [err(litellm.AuthenticationError)]
    with pytest.raises(LLMError):
        await provider.chat_json("planner", MSGS)


# --------------------------------------------------------------------------- #
# Model resolution
# --------------------------------------------------------------------------- #

def test_auto_prefers_cloud_then_custom_then_local(llm, monkeypatch):
    assert provider._default_model().startswith("ollama_chat/")
    vault.set_custom_endpoint("http://box/v1", "m1")
    assert provider._default_model() == "custom/m1"
    monkeypatch.setenv("GROQ_API_KEY", "gsk_x")
    assert provider._default_model() == CLOUD_DEFAULTS["groq"]


def test_overrides_win_over_the_default(openai):
    repositories.set_setting("model_map", {"planner": "cli/codex/default", "verifier": ""})
    emap = provider.effective_model_map()
    assert emap["planner"] == "cli/codex/default"
    assert all(emap[r] == CLOUD for r in AGENT_ROLES if r != "planner")


async def test_a_pinned_provider_is_never_swapped_for_another(openai):
    vault.setup("pw-123456")
    vault.set_key("anthropic", "sk-ant-key")
    vault.set_active_llm("cloud", "anthropic")
    vault.lock()
    assert provider._default_model() == CLOUD_DEFAULTS["anthropic"]

    openai.installed = ["qwen3:4b"]
    vault.set_local_model("qwen3:4b")
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.kind == "auth" and "locked" in info.value.message
    assert openai.calls == []

    status = await provider.llm_status()
    assert (status.mode, status.active_provider, status.note) == ("none", "anthropic", "vault_locked")


async def test_status_of_each_selection(llm, monkeypatch):
    async def _status():
        s = await provider.llm_status()
        return s.mode, s.active_provider, s.note

    assert await _status() == ("none", None, None)
    llm.installed = ["a"]
    assert await _status() == ("local", "ollama", None)
    vault.set_active_llm("cloud", "openai")
    assert await _status() == ("none", "openai", "no_key")
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    assert await _status() == ("cloud", "openai", None)
    vault.set_active_llm("custom")
    assert await _status() == ("none", "custom", "endpoint_not_configured")
    with pytest.raises(LLMError) as info:
        await provider.chat("planner", MSGS)
    assert info.value.provider == "custom"
    vault.set_custom_endpoint("http://box/v1", "m1")
    assert await _status() == ("custom", "custom", None)
    vault.set_active_llm("cli", "claude", "sonnet", "high")
    assert await _status() == ("cli", "claude", "cli_not_installed")
    status = await provider.llm_status()
    assert status.default_model == status.effective_models.planner == "cli/claude/sonnet#high"
    vault.set_active_llm("ollama")
    llm.installed = []
    assert await _status() == ("none", "ollama", "ollama_unavailable")


@pytest.fixture
def run_override():
    yield provider.use_run_llm
    provider.use_run_llm(None)


async def test_a_run_override_beats_the_saved_choice_everywhere(openai, monkeypatch, run_override):
    """A run resumed elsewhere must not go back to the blocked provider for some roles."""
    monkeypatch.setenv("GROQ_API_KEY", "gsk_x")
    vault.set_active_llm("cloud", "openai")
    repositories.set_setting("model_map", {"synthesizer": "openai/gpt-picked", "verifier": CLOUD})
    run_override({"kind": "cloud", "provider": "groq"})
    assert set(provider.effective_model_map().values()) == {CLOUD_DEFAULTS["groq"]}
    assert provider.escalate("verifier").startswith("groq/")
    openai.script = ["fine"]
    assert await provider.chat("synthesizer", MSGS) == "fine"
    assert openai.models == [CLOUD_DEFAULTS["groq"]]
    status = await provider.llm_status()
    assert (status.mode, status.active_provider) == ("cloud", "groq")
    assert status.default_model == CLOUD_DEFAULTS["groq"]

    run_override(None)
    status = await provider.llm_status()
    assert (status.active_provider, status.effective_models.synthesizer) == ("openai", "openai/gpt-picked")


async def test_an_exact_model_is_never_replaced(openai):
    openai.installed = ["qwen3:4b"]
    vault.set_local_model("qwen3:4b")
    events.begin_run(1)
    openai.script = [err(litellm.AuthenticationError)]
    with pytest.raises(LLMError) as info:
        await provider.chat_json(CLOUD, MSGS, exact=True)
    assert info.value.kind == "auth" and openai.models == [CLOUD] and openai.frames == []


async def test_auto_mentions_locked_keys(llm):
    vault.setup("pw-123456")
    vault.set_key("openai", "sk-key")
    vault.lock()
    llm.installed = ["a"]
    status = await provider.llm_status()
    assert (status.mode, status.note) == ("local", "vault_locked")


def test_escalate(openai, monkeypatch):
    assert provider.escalate("verifier") == CLOUD_STRONG["openai"]
    # A model the user picked is not replaced: "stronger" is unknown.
    vault.set_active_llm("cloud", "openai", "gpt-picked")
    assert provider.escalate("verifier") == "openai/gpt-picked"
    for kind, name in (("cli", "claude"), ("custom", None)):
        vault.set_custom_endpoint("http://box/v1", "m1")
        vault.set_active_llm(kind, name)
        assert provider.escalate("verifier") == provider.resolve("verifier")
    monkeypatch.setattr(provider, "next_local_tier", lambda name, ram_clamped: "bigger")
    vault.set_active_llm("ollama", None, "small")
    assert provider.escalate("verifier") == "ollama_chat/bigger"


def test_every_cloud_provider_has_a_default_and_a_strong_model():
    assert set(CLOUD_DEFAULTS) == set(CLOUD_STRONG) == set(vault.CLOUD_ENV)
    for table in (CLOUD_DEFAULTS, CLOUD_STRONG):
        for name, model in table.items():
            assert provider._provider_of(model) == name


# --------------------------------------------------------------------------- #
# CLI models (see test_agent_cli.py; none is installed here)
# --------------------------------------------------------------------------- #

async def test_cli_models_stop_at_the_seam_and_never_reach_litellm(openai):
    openai.installed = ["qwen3:4b"]
    vault.set_local_model("qwen3:4b")
    with pytest.raises(LLMError) as info:
        await provider.chat("cli/claude/sonnet#high", MSGS)
    assert info.value.kind == "not_installed" and info.value.provider == "claude"
    tokens, exc = await collect("cli/opencode/anthropic/x", MSGS)
    assert tokens == [] and exc.kind == "not_installed" and exc.provider == "opencode"
    with pytest.raises(LLMError) as info:
        await provider.chat("cli/unknown/x", MSGS)
    assert info.value.kind == "bad_request"
    assert openai.calls == []


async def test_a_cli_plugged_into_the_seam_serves_all_three_calls(llm, monkeypatch):
    async def _cli(model, messages, *, role, json_mode=False):
        for part in ('{"a"', ": 1}"):
            yield part

    monkeypatch.setattr(provider, "_cli_stream", _cli)
    vault.set_active_llm("cli", "codex")
    assert await provider.chat("planner", MSGS) == '{"a": 1}'
    assert await provider.chat_json("planner", MSGS) == {"a": 1}
    assert await collect("planner", MSGS) == (['{"a"', ": 1}"], None)
    assert (await provider.probe_model("planner"))["ok"]


# --------------------------------------------------------------------------- #
# Probes
# --------------------------------------------------------------------------- #

async def test_probe_gives_reasoning_models_room_to_answer(openai):
    openai.script = ["OK"]
    result = await provider.probe_model("planner")
    assert result["ok"] and result["sample"] == "OK" and result["error"] is None
    assert openai.calls[0]["max_tokens"] >= 256


async def test_probe_accepts_a_model_that_only_got_to_think(openai):
    openai.script = [NS(choices=[NS(message=NS(content=None, reasoning_content="Hmm"))])]
    assert (await provider.validate_key("openai", "sk-x"))["ok"]
    openai.script = [reply("")]
    result = await provider.validate_key("openai", "sk-x")
    assert not result["ok"] and result["error"]


async def test_probe_reports_failures_and_never_falls_back(openai):
    vault.set_local_model("qwen3:4b")
    openai.installed = ["qwen3:4b"]
    openai.script = [err(litellm.AuthenticationError, "Incorrect API key AIzaSyABCDEFGHIJ1234567")]
    result = await provider.probe_model("planner")
    assert (result["ok"], result["kind"]) == (False, "auth")
    assert "AIza" not in result["error"]
    assert openai.models == [CLOUD]
    assert (await provider.probe_model("anthropic/claude-x"))["kind"] == "auth"  # no key
    assert (await provider.probe_model("cli/claude/default"))["kind"] == "not_installed"


async def test_probe_input_checks(llm):
    assert (await provider.validate_key("nope", "k"))["error"]
    assert (await provider.validate_key("openai", ""))["error"] == "empty key"
    assert not (await provider.test_endpoint("", "m"))["ok"]
    llm.script = [err(litellm.APIConnectionError, "Connection refused")]
    result = await provider.test_endpoint("http://box/v1", "m")
    assert result["kind"] == "unavailable"
    assert llm.calls[0]["api_base"] == "http://box/v1" and llm.calls[0]["model"] == "openai/m"
