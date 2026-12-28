"""Typed LLM errors: classification, reset times, redaction."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import httpx
import litellm
import pytest

from advanced_web_search.llm.errors import (
    LLMError,
    from_exception,
    redact,
    reraise_blocking,
    retry_delay,
)


def _litellm(cls, message, **kw):
    return cls(message=message, llm_provider="openai", model="m", **kw)


@pytest.mark.parametrize("exc, kind", [
    (_litellm(litellm.AuthenticationError, "bad key"), "auth"),
    (litellm.BadRequestError("API key not valid. Please pass a valid API key.", "m", "gemini"), "auth"),
    (Exception("The api_key client option must be set"), "auth"),
    (_litellm(litellm.RateLimitError, "slow down"), "rate_limit"),
    (litellm.BadRequestError("Your credit balance is too low", "m", "anthropic"), "rate_limit"),
    (_litellm(litellm.Timeout, "timed out"), "timeout"),
    (asyncio.TimeoutError(), "timeout"),
    (_litellm(litellm.ContextWindowExceededError, "too long"), "bad_request"),
    (_litellm(litellm.NotFoundError, "no such model"), "bad_request"),
    (_litellm(litellm.InternalServerError, "boom"), "server"),
    (_litellm(litellm.ServiceUnavailableError, "overloaded"), "server"),
    (_litellm(litellm.APIConnectionError, "Cannot connect to host localhost:11434"), "unavailable"),
    (httpx.ConnectError("All connection attempts failed"), "unavailable"),
    (httpx.RemoteProtocolError("Server disconnected"), "server"),
    # litellm wraps unrelated failures in APIConnectionError; those are not "down".
    (_litellm(litellm.APIConnectionError, "'NoneType' object is not iterable"), "unknown"),
    (ValueError("odd"), "unknown"),
])
def test_classification(exc, kind):
    err = from_exception(exc, provider="p")
    assert err.kind == kind and err.provider == "p" and err.message
    assert err.blocking == (kind in {"auth", "rate_limit", "not_installed", "unavailable"})


def test_ollama_model_that_was_never_pulled():
    exc = _litellm(litellm.NotFoundError, "model 'qwen3:4b' not found")
    assert from_exception(exc, provider="ollama").kind == "not_installed"
    assert from_exception(exc, provider="openai").kind == "bad_request"


def test_connection_failure_is_found_in_the_cause_chain():
    try:
        try:
            raise httpx.ConnectError("x")
        except httpx.ConnectError as inner:
            raise _litellm(litellm.APIConnectionError, "Connection error.") from inner
    except litellm.APIConnectionError as exc:
        assert from_exception(exc).kind == "unavailable"


def test_message_is_the_providers_own_sentence():
    exc = _litellm(
        litellm.AuthenticationError,
        'AnthropicException - {"type":"error","error":{"type":"authentication_error",'
        '"message":"invalid x-api-key"},"request_id":"r"}',
    )
    assert from_exception(exc).message == "invalid x-api-key"
    assert len(from_exception(Exception("x" * 5000)).message) <= 400


def test_an_empty_balance_is_not_worth_a_retry():
    assert from_exception(_litellm(litellm.RateLimitError, "slow down")).retryable
    assert not from_exception(
        _litellm(litellm.RateLimitError, "You exceeded your current quota")).retryable


def _seconds_until(iso: str) -> float:
    return (datetime.fromisoformat(iso.replace("Z", "+00:00")) - datetime.now(timezone.utc)).total_seconds()


def test_reset_time_reaches_the_error():
    response = httpx.Response(429, headers={"retry-after": "3600"}, request=httpx.Request("POST", "http://x"))
    err = from_exception(_litellm(litellm.RateLimitError, "limit", response=response))
    assert err.resets_at.endswith("Z")
    assert 3590 <= _seconds_until(err.resets_at) <= 3601
    assert from_exception(_litellm(litellm.RateLimitError, "limit")).resets_at is None


_IN_AN_HOUR = datetime.now(timezone.utc) + timedelta(hours=1)


@pytest.mark.parametrize("headers, text, low, high", [
    ({"retry-after-ms": "1500"}, "", 1.5, 1.5),
    ({"retry-after": "20"}, "", 20, 20),
    ({"retry-after": format_datetime(_IN_AN_HOUR, usegmt=True)}, "", 3000, 3600),
    ({}, "Please try again in 7.66s. Visit ...", 7.66, 7.66),
    ({}, "Please try again in 1m2.5s.", 62.5, 62.5),
    ({}, "Please try again in 120ms.", 0.12, 0.12),
    ({}, '"retryDelay": "32s"', 32, 32),
    ({"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "6m0s",
      "x-ratelimit-remaining-requests": "99", "x-ratelimit-reset-requests": "9h"}, "", 360, 360),
    ({"anthropic-ratelimit-tokens-remaining": "0",
      "anthropic-ratelimit-tokens-reset": _IN_AN_HOUR.isoformat()}, "", 3000, 3600),
    ({"x-ratelimit-remaining": "0",
      "x-ratelimit-reset": str(int(_IN_AN_HOUR.timestamp() * 1000))}, "", 3000, 3600),
])
def test_retry_delay(headers, text, low, high):
    assert low <= retry_delay(headers, text) <= high


def test_retry_delay_unknown():
    assert retry_delay({"x-ratelimit-remaining": "5", "x-ratelimit-reset": "60"}, "slow down") is None
    assert retry_delay({"retry-after": "soon"}, "") is None


@pytest.mark.parametrize("secret", [
    "sk-abcdefghijklmnop", "sk-ant-api03-AbC_def-123", "sk-proj-abc123def456",
    "AIzaSyA1234567890abcdefghijklmnopqrstuv", "gsk_abcdefghijklmnop1234",
    "hf_abcdefghijklmnop", "ghp_abcdefghijklmnop1234", "tvly-abcdefgh1234",
])
def test_redacts_known_key_formats(secret):
    for text in (f"Incorrect API key provided: {secret}.", f'{{"key":"{secret}"}}', secret):
        assert secret not in redact(text) and "[REDACTED]" in redact(text)


@pytest.mark.parametrize("text, secret", [
    ("Authorization: Bearer abc.def-ghi123", "abc.def-ghi123"),
    ("api_key='0123456789abcdef'", "0123456789abcdef"),
    ('{"access_token": "opaque-value-1"}', "opaque-value-1"),
    ("GET https://x/v1?key=opaquevalue&alt=sse failed", "opaquevalue"),
])
def test_redacts_labelled_values(text, secret):
    assert secret not in redact(text)


def test_redaction_leaves_ordinary_text_alone():
    for text in (
        "invalid x-api-key", "The api_key client option must be set",
        "The task-specific model risk-aware was not found", "max_tokens: 4096 exceeds 2048",
    ):
        assert redact(text) == text


def test_the_error_itself_is_always_redacted():
    err = LLMError("auth", "key gsk_abcdefgh12345678 refused", provider="groq")
    assert "gsk_" not in err.message + str(err) + repr(err) + str(err.to_dict())
    assert from_exception(Exception("no: plainsecret"), secrets=("plainsecret",)).message == "no: [REDACTED]"


def test_to_dict_and_defaults():
    assert LLMError("rate_limit", provider="claude", resets_at="2026-01-01T00:00:00Z").to_dict() == {
        "kind": "rate_limit", "provider": "claude", "message": "The usage limit was reached.",
        "resets_at": "2026-01-01T00:00:00Z", "blocking": True,
    }


def test_reraise_blocking():
    blocking, ordinary = LLMError("auth"), LLMError("timeout")
    with pytest.raises(LLMError) as info:
        reraise_blocking(blocking)
    assert info.value is blocking
    for other in (ordinary, ValueError(), None, "text"):
        assert reraise_blocking(other) is None
