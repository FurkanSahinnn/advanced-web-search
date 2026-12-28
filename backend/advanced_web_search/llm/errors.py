"""
Typed LLM failures shared by the API providers and the agent CLIs.

``kind`` drives behaviour (``blocking`` ones end the run because every further
call would fail the same way) and ``message`` is safe to store and show: it is
redacted and short.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Literal, Mapping, Optional

ErrorKind = Literal[
    "auth", "rate_limit", "timeout", "not_installed",
    "unavailable", "bad_request", "server", "unknown",
]
BLOCKING_KINDS = frozenset({"auth", "rate_limit", "not_installed", "unavailable"})

_DEFAULT_MESSAGES: dict[str, str] = {
    "auth": "Authentication failed. Check the API key or sign in again.",
    "rate_limit": "The usage limit was reached.",
    "timeout": "The model did not respond in time.",
    "not_installed": "The tool or model is not installed.",
    "unavailable": "The model provider could not be reached.",
    "bad_request": "The provider rejected the request.",
    "server": "The provider had an internal error.",
    "unknown": "The model call failed.",
}
_MAX_MESSAGE = 400


# --------------------------------------------------------------------------- #
# Redaction
# --------------------------------------------------------------------------- #

_REDACTED = "[REDACTED]"
# Whole tokens recognisable by their prefix.
_TOKEN_RE = re.compile(
    r"""\b(?:
        sk-[A-Za-z0-9_\-*.]{4,}            # OpenAI, Anthropic (sk-ant-), DeepSeek, OpenRouter
      | AIza[A-Za-z0-9_\-]{6,}             # Google
      | gsk_[A-Za-z0-9_\-]{4,}             # Groq
      | xai-[A-Za-z0-9_\-]{8,}
      | hf_[A-Za-z0-9]{8,}
      | tvly-[A-Za-z0-9_\-]{4,}
      | gh[pousr]_[A-Za-z0-9]{8,}
      | github_pat_[A-Za-z0-9_]{8,}
      | eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)?   # JWT
    )""",
    re.X,
)
# Values recognisable by what precedes them; the label is kept.
_BEARER_RE = re.compile(r"\b(bearer|authorization\s*:\s*basic)\s+[A-Za-z0-9._~+/=\-]{6,}", re.I)
_FIELD_RE = re.compile(
    r"""((?:api[_\- ]?key|access[_\-]?token|refresh[_\-]?token|auth[_\-]?token|secret|password)
        ["']?\s*[=:]\s*["']?)[^\s"',;}&]{4,}""",
    re.I | re.X,
)
_URL_KEY_RE = re.compile(r"([?&](?:key|token|api_key)=)[^&\s\"']+", re.I)


def redact(text: Any, *secrets: str | None) -> str:
    """Remove credentials from a message. ``secrets`` are scrubbed verbatim."""
    out = str(text or "")
    for secret in secrets:
        if secret and len(secret) >= 4:
            out = out.replace(secret, _REDACTED)
    out = _BEARER_RE.sub(rf"\1 {_REDACTED}", out)
    out = _TOKEN_RE.sub(_REDACTED, out)
    out = _URL_KEY_RE.sub(rf"\1{_REDACTED}", out)
    return _FIELD_RE.sub(rf"\1{_REDACTED}", out)


# --------------------------------------------------------------------------- #
# The error type
# --------------------------------------------------------------------------- #

class LLMError(Exception):
    """A model call failed. ``message`` is always redacted."""

    def __init__(
        self,
        kind: ErrorKind,
        message: str = "",
        *,
        provider: str = "",
        resets_at: str | None = None,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        self.kind: ErrorKind = kind if kind in _DEFAULT_MESSAGES else "unknown"
        self.provider = provider or ""
        self.message = redact(message).strip() or _DEFAULT_MESSAGES[self.kind]
        self.resets_at = resets_at
        # For the provider layer's short retries; not part of to_dict().
        self.retryable = retryable
        self.retry_after = retry_after
        super().__init__(self.message)

    @property
    def blocking(self) -> bool:
        """True when repeating calls in this run is pointless."""
        return self.kind in BLOCKING_KINDS

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "provider": self.provider,
            "message": self.message,
            "resets_at": self.resets_at,
            "blocking": self.blocking,
        }


def reraise_blocking(exc: Any) -> None:
    """Re-raise a blocking LLMError; return for anything else.

    First statement of a node's broad ``except Exception`` block (and applied to
    the results of ``gather(return_exceptions=True)``), so a node keeps degrading
    on ordinary failures but never papers over "you are signed out".
    """
    if isinstance(exc, LLMError) and exc.blocking:
        raise exc


# --------------------------------------------------------------------------- #
# Conversion from litellm / httpx / anything
# --------------------------------------------------------------------------- #

_AUTH_TEXT = re.compile(
    r"api[_\- ]?key\b.{0,60}?\b(?:missing|invalid|incorrect|not valid|not found|expired|must be set|required)"
    r"|(?:missing|invalid|incorrect|no|expired)\b.{0,30}?\bapi[_\- ]?key|unauthori[sz]ed"
    r"|API_KEY_INVALID|authentication[_ ]error",
    re.I,
)
_QUOTA_TEXT = re.compile(
    r"insufficient[_ ](?:quota|balance|credits)|exceeded your current quota|credit balance is too low"
    r"|billing hard limit|payment required|requires more credits",
    re.I,
)
_CONNECT_TEXT = re.compile(
    r"connection refused|cannot connect|connect call failed|all connection attempts failed"
    r"|failed to establish|name or service not known|nodename nor servname|getaddrinfo"
    r"|temporary failure in name resolution|network is unreachable|no route to host"
    r"|certificate verify failed",
    re.I,
)
_OLLAMA_MISSING_TEXT = re.compile(r"model ['\"]?[^'\"\s]+['\"]? not found|try pulling it", re.I)


def _chain(exc: BaseException) -> list[BaseException]:
    out: list[BaseException] = []
    cur: BaseException | None = exc
    while cur is not None and cur not in out and len(out) < 8:
        out.append(cur)
        cur = cur.__cause__ or cur.__context__
    return out


def _headers(exc: BaseException) -> dict[str, str]:
    merged: dict[str, str] = {}
    for source in (
        getattr(exc, "litellm_response_headers", None),
        getattr(getattr(exc, "response", None), "headers", None),
    ):
        try:
            merged.update({str(k).lower(): str(v) for k, v in dict(source or {}).items()})
        except Exception:
            continue
    return merged


_DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ms|h|m|s)(?![a-z])", re.I)
_RETRY_TEXT = re.compile(
    r"(?:try again in|retry in|retry after|retryDelay\W+)\s*((?:\d+(?:\.\d+)?\s*(?:ms|h|m|s)\s*)+)", re.I
)
_UNIT = {"ms": 0.001, "s": 1.0, "m": 60.0, "h": 3600.0}


def _duration(text: str) -> float | None:
    """Seconds in strings such as ``7.66s``, ``6m0s`` or ``120ms``."""
    parts = _DURATION_RE.findall(text or "")
    return sum(float(n) * _UNIT[u.lower()] for n, u in parts) if parts else None


def _reset_value(value: str) -> float | None:
    """Seconds from now for a reset header (seconds, duration, date or epoch)."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        num = float(value)
    except ValueError:
        pass
    else:
        if num > 1e11:  # epoch milliseconds
            return num / 1000 - time.time()
        if num > 1e9:  # epoch seconds
            return num - time.time()
        return num
    if (dur := _duration(value)) is not None and re.fullmatch(r"[\d.\s a-z]+", value, re.I):
        return dur
    for parse in (
        lambda v: datetime.fromisoformat(v.replace("Z", "+00:00")),
        parsedate_to_datetime,
    ):
        try:
            when = parse(value)
        except (ValueError, TypeError):
            continue
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return when.timestamp() - time.time()
    return None


def retry_delay(headers: Mapping[str, str], text: str) -> float | None:
    """Seconds until the limit resets, from headers or the message; else None."""
    if (ms := headers.get("retry-after-ms")) is not None:
        try:
            return max(0.0, float(ms) / 1000)
        except ValueError:
            pass
    if (delay := _reset_value(headers.get("retry-after", ""))) is not None:
        return max(0.0, delay)
    if (m := _RETRY_TEXT.search(text)) and (delay := _duration(m.group(1))) is not None:
        return delay
    # Per-dimension headers are always present; only the exhausted ones matter.
    delays: list[float] = []
    for name, value in headers.items():
        if "ratelimit" not in name or "reset" not in name:
            continue
        remaining = headers.get(name.replace("reset", "remaining"))
        if remaining is not None and remaining.strip() not in ("0", "0.0"):
            continue
        if (delay := _reset_value(value)) is not None and delay > 0:
            delays.append(delay)
    return max(delays) if delays else None


def iso_in(seconds: float) -> str:
    """The UTC time ``seconds`` from now as an ISO string."""
    when = datetime.now(timezone.utc) + timedelta(seconds=seconds)
    return when.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _detail(text: str) -> str:
    """The human part of a provider error: its JSON ``message`` when there is one."""
    from .json_extract import extract_json

    data = extract_json(text[text.find("{"):]) if "{" in text else None
    for _ in range(3):  # {"error": {"message": ...}} and [{"error": ...}] nestings
        if isinstance(data, list) and data:
            data = data[0]
        if not isinstance(data, dict):
            break
        inner = data.get("error")
        msg = data.get("message") or (inner if isinstance(inner, str) else None)
        if isinstance(msg, str) and msg.strip():
            text = msg
            break
        data = inner
    # Without a JSON body: drop litellm's "litellm.X: YException - " prefixes.
    text = text.split("Original exception:")[0]
    text = re.sub(r"^(?:\s*(?:litellm\.)?\w+(?:Error|Exception|Timeout)\s*(?::|-)\s*)+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= _MAX_MESSAGE else text[: _MAX_MESSAGE - 1].rstrip() + "…"


def _classify(exc: BaseException, text: str) -> ErrorKind:
    import asyncio

    names = {c.__name__ for c in type(exc).__mro__}
    status = getattr(exc, "status_code", None)
    status = status if isinstance(status, int) else None

    if names & {"PaymentRequiredError", "BudgetExceededError"} or status == 402 or _QUOTA_TEXT.search(text):
        return "rate_limit"
    if names & {"ContextWindowExceededError", "ContentPolicyViolationError"}:
        return "bad_request"
    if names & {"RateLimitError"} or status == 429:
        return "rate_limit"
    if names & {"AuthenticationError", "PermissionDeniedError"} or status in (401, 403):
        return "auth"
    # litellm.Timeout derives from APIConnectionError, so it has to come first.
    if names & {"Timeout", "APITimeoutError"} or isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return "timeout"
    if status in (408, 504) and "APIConnectionError" not in names:
        return "timeout"
    # Several providers report a bad key as a plain 400 (Gemini) or litellm
    # raises an unrelated class before any request is made (OpenAI, no key).
    if _AUTH_TEXT.search(text):
        return "auth"
    if names & {"NotFoundError", "BadRequestError", "UnprocessableEntityError"} or status in (400, 404, 413, 422):
        return "bad_request"

    links = _chain(exc)
    if any(
        type(e).__name__ in {"ConnectError", "ConnectTimeout", "ClientConnectorError"}
        or isinstance(e, ConnectionRefusedError)
        for e in links
    ) or _CONNECT_TEXT.search(text):
        return "unavailable"
    if status is not None and status >= 500 and "APIConnectionError" not in names:
        return "server"
    if any(
        isinstance(e, ConnectionError)
        or type(e).__name__ in {"RemoteProtocolError", "ReadError", "ServerDisconnectedError"}
        for e in links
    ) or re.search(r"server disconnected|connection (?:reset|aborted)|incomplete chunked", text, re.I):
        return "server"
    return "unknown"


def from_exception(
    exc: BaseException, *, provider: str = "", secrets: tuple[Optional[str], ...] = ()
) -> LLMError:
    """Map any exception raised by a provider call to an :class:`LLMError`."""
    if isinstance(exc, LLMError):
        return exc
    text = str(exc)
    kind = _classify(exc, text)
    detail = redact(_detail(text), *secrets)
    retryable = kind in ("server", "unavailable")
    retry_after = resets_at = None

    if kind == "rate_limit":
        retryable = not _QUOTA_TEXT.search(text)  # an empty balance does not refill
        if (retry_after := retry_delay(_headers(exc), text)) is not None:
            resets_at = iso_in(retry_after)
    elif kind == "timeout":
        detail = _DEFAULT_MESSAGES["timeout"]
    elif kind == "bad_request" and provider == "ollama" and _OLLAMA_MISSING_TEXT.search(text):
        kind = "not_installed"
    if not detail:
        detail = _DEFAULT_MESSAGES[kind] if kind != "unknown" else type(exc).__name__
    return LLMError(
        kind, detail, provider=provider, resets_at=resets_at,
        retryable=retryable, retry_after=retry_after,
    )


__all__ = [
    "BLOCKING_KINDS", "ErrorKind", "LLMError", "from_exception",
    "iso_in", "redact", "reraise_blocking", "retry_delay",
]
