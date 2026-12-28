"""What the three CLI adapters share: the turn they get, the events they yield."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from ..errors import ErrorKind, LLMError
from ..model_ids import CLI_LABELS

DEFAULT_SYSTEM = "You are a careful research assistant."

LOGIN_COMMANDS = {
    "claude": "claude auth login",
    "codex": "codex login",
    "opencode": "opencode auth login",
}
INSTALL_COMMANDS = {
    "claude": "npm install -g @anthropic-ai/claude-code",
    "codex": "npm install -g @openai/codex",
    "opencode": "npm install -g opencode-ai",
}


# --------------------------------------------------------------------------- #
# Input
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Turn:
    """One request. ``model``/``effort`` are None when the CLI should decide."""
    system: str
    prompt: str
    model: Optional[str] = None
    effort: Optional[str] = None


@dataclass(frozen=True)
class Timeouts:
    """Seconds. ``idle`` counts from the last sign of progress, not of life."""
    handshake: float = 45.0
    idle: float = 300.0
    total: float = 1800.0
    # How long a CLI may keep retrying a failing request by itself.
    stall: float = 60.0


# The model name ends up in argv and the CLI's config: no leading dash, no spaces.
_MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+~\[\]-]{0,199}")
_EFFORT_RE = re.compile(r"[a-z][a-z_-]{1,19}")


def check_model(cli: str, model: str, effort: str | None) -> None:
    if not _MODEL_RE.fullmatch(model):
        raise LLMError("bad_request", f"Invalid model name for {CLI_LABELS[cli]}.", provider=cli)
    if effort is not None and not _EFFORT_RE.fullmatch(effort):
        raise LLMError("bad_request", f"Invalid effort level for {CLI_LABELS[cli]}.", provider=cli)


def build_turn(messages: list[dict], *, model: str, effort: str | None, json_mode: bool) -> Turn:
    """Flatten a chat into a system prompt and ONE user turn.

    The CLIs answer every user message they read, so earlier turns are written
    into the single turn as a transcript instead of being replayed.
    """
    system = "\n\n".join(_text(m) for m in messages if m.get("role") == "system").strip()
    turns = [(m.get("role") or "user", _text(m)) for m in messages if m.get("role") != "system"]
    turns = [(role, text) for role, text in turns if text.strip()]
    if all(role == "user" for role, _ in turns):
        prompt = "\n\n".join(text for _, text in turns)
    else:
        prompt = "## Conversation so far\n\n" + "\n\n".join(
            f"{'User' if role == 'user' else 'Assistant'}: {text}" for role, text in turns[:-1]
        )
        role, text = turns[-1]
        prompt += (
            f"\n\n## Current message\n\n{text}" if role == "user"
            else f"\n\n## Continue this reply\n\nAssistant: {text}"
        )
    if re.match(r"\W*?/", prompt):
        # Claude Code and OpenCode run a message that starts with a slash as a command, and
        # OpenCode 1.x then runs !`...` in it in a shell. What they skip before the slash
        # differs from str.strip(), e.g. U+FEFF, so any text before the first word counts.
        prompt = f"Message:\n\n{prompt}"
    if json_mode:
        system = (
            f"{system}\n\nYour whole reply must be one valid JSON value: "
            "no introduction, no remarks, no code fences."
        ).strip()
    return Turn(
        system=system or DEFAULT_SYSTEM,
        prompt=prompt or "Continue.",
        model=None if model == "default" else model,
        effort=effort,
    )


def _text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # OpenAI-style content parts
        return "\n".join(
            str(p.get("text") or "") for p in content if isinstance(p, dict) and p.get("text")
        )
    return ""


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class Usage:
    """``input_tokens`` includes cached ones, ``output_tokens`` the thinking."""
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class LimitWindow:
    id: str
    label: str
    used_percent: float
    resets_at: Optional[str] = None


@dataclass(frozen=True)
class Limits:
    windows: tuple[LimitWindow, ...]


Event = Text | Usage | Limits

_WINDOWS = {300: ("five_hour", "5 hours"), 10080: ("seven_day", "7 days")}


def limit_window(minutes: Any, used: Any, resets_at: str | None) -> LimitWindow | None:
    if not is_number(used):
        return None
    if minutes in _WINDOWS:
        wid, label = _WINDOWS[minutes]
    elif is_number(minutes) and minutes > 0:
        days, hours = minutes / 1440, minutes / 60
        wid = f"{int(minutes)}m"
        label = f"{days:g} days" if days >= 2 else f"{hours:g} hours"
    else:
        wid, label = "limit", "Limit"
    return LimitWindow(wid, label, round(min(100.0, max(0.0, float(used))), 1), resets_at)


# --------------------------------------------------------------------------- #
# What a status probe finds
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class Model:
    id: str
    label: str
    efforts: tuple[str, ...] = ()
    default_effort: Optional[str] = None
    is_default: bool = False
    # The CLI's own words; presets use them to tell a light model from a strong one.
    description: str = ""


@dataclass(frozen=True)
class Probe:
    signed_in: bool
    version: Optional[str] = None
    account: Optional[str] = None
    plan: Optional[str] = None
    models: tuple[Model, ...] = ()
    limits: tuple[LimitWindow, ...] = ()


# --------------------------------------------------------------------------- #
# Small helpers for untyped JSON and error texts
# --------------------------------------------------------------------------- #

def obj(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def items(value: Any) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def string(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def count(value: Any) -> int:
    return max(0, int(value)) if is_number(value) else 0


def iso(epoch: Any) -> str | None:
    """Epoch seconds as an ISO UTC time."""
    if not is_number(epoch) or epoch <= 0:
        return None
    try:
        when = datetime.fromtimestamp(epoch, timezone.utc)
    except (OverflowError, OSError, ValueError):
        return None
    return when.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def short(text: str, limit: int = 300) -> str:
    text = re.sub(r"\s+", " ", re.sub(r"\x1b\[[0-9;]*m", "", text or "")).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


_LIMIT_TEXT = re.compile(
    r"(?:usage|session|weekly|free|spend|rate)[ _-]?(?:usage )?limit|limit (?:has been )?reached"
    r"|hit your .{0,40}limit|quota|out of (?:credits|usage)|insufficient (?:credits|balance|funds)"
    r"|credit balance|billing|too many requests|payment required",
    re.I,
)
_AUTH_TEXT = re.compile(
    r"not logged in|log ?in\b|sign(?:ed)?[ -]?in|/login|unauthori[sz]ed|authenticat"
    r"|(?:invalid|missing|expired|incorrect|bad|no)\b.{0,20}(?:api[ _-]?key|token|credential)",
    re.I,
)
_REQUEST_TEXT = re.compile(
    r"prompt is too long|(?:context|input).{0,20}(?:window|length|too long)|model.{0,60}not (?:found|exist)",
    re.I,
)
_NETWORK_TEXT = re.compile(
    r"connection (?:failed|refused|error)|network|enotfound|econn|getaddrinfo|proxy", re.I
)
_OLD_CLI_TEXT = re.compile(r"unknown (?:option|argument|command)|unexpected argument|unrecognized", re.I)


def kind_for(status: Any = None, text: str = "") -> ErrorKind:
    """The error kind for an HTTP status and/or a message in plain words."""
    if status in (401, 403):
        return "auth"
    if status in (402, 429):
        return "rate_limit"
    if status in (408, 504):
        return "timeout"
    if isinstance(status, int) and status >= 500:
        return "server"
    if isinstance(status, int) and status >= 400:
        return "bad_request"
    if _REQUEST_TEXT.search(text):
        return "bad_request"
    if _LIMIT_TEXT.search(text):
        return "rate_limit"
    if _AUTH_TEXT.search(text):
        return "auth"
    if _NETWORK_TEXT.search(text):
        return "unavailable"
    return "server"


def failure(
    cli: str, kind: ErrorKind, detail: str = "", *, resets_at: str | None = None
) -> LLMError:
    """An LLMError that names the CLI and says what the user can do."""
    label = CLI_LABELS[cli]
    detail = short(detail)
    if kind == "auth":
        message = f"{label} is not signed in. Run `{LOGIN_COMMANDS[cli]}` in a terminal."
    elif kind == "timeout":
        message = f"{label} did not answer in time."
    elif kind == "rate_limit":
        message = f"The usage limit of {label} was reached."
    elif kind == "server" and not detail:
        message = f"{label} stopped without an answer."
    else:
        message = f"{label}:"
    if detail and kind != "timeout":
        message += f" {detail}" if message.endswith(":") else f" ({detail})"
    return LLMError(kind, message, provider=cli, resets_at=resets_at)


def exit_failure(cli: str, code: int | None, stderr: str) -> LLMError:
    """The error for a process that ended before it finished the turn."""
    last = short(" ".join(line for line in stderr.splitlines()[-6:] if line.strip()))
    if _OLD_CLI_TEXT.search(last):
        return outdated(cli)
    kind = kind_for(text=last) if last else "server"
    if kind in ("auth", "rate_limit"):
        return failure(cli, kind, last)
    how = f"signal {-code}" if code is not None and code < 0 else f"code {code}"
    return failure(cli, "server", f"exited before finishing ({how})" + (f": {last}" if last else ""))


def outdated(cli: str) -> LLMError:
    """For a version that cannot be run without tools; nothing was sent to it."""
    return LLMError(
        "unavailable",
        f"This version of {CLI_LABELS[cli]} is too old to be used safely. "
        f"Update it: {INSTALL_COMMANDS[cli]}@latest",
        provider=cli,
    )
