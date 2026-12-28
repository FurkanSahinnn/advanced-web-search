"""The user's own ``claude``, ``codex`` and ``opencode`` as LLM providers.

``stream`` is the way to run a turn, ``status`` tells what is installed and usable, and
``shutdown`` ends every child process. The CLIs sign in by themselves: no key or token
passes through this app. Every call is a fresh process without tools, see the notes in
each adapter.
"""

from __future__ import annotations

import asyncio
import os
import weakref
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing

from ..errors import LLMError
from ..model_ids import CliModel
from . import discovery, presets, process, status
from .base import Limits, Text, Timeouts, Usage, build_turn, check_model
from .env import remove_scratch

TIMEOUTS = Timeouts()
DEFAULT_CONCURRENCY = 2

# asyncio primitives belong to one event loop; tests and `doctor` use their own.
_semaphores: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Semaphore]] = (
    weakref.WeakKeyDictionary()
)


def concurrency() -> int:
    """How many processes of one CLI may run at a time (AWSEARCH_CLI_CONCURRENCY)."""
    try:
        return min(16, max(1, int(os.getenv("AWSEARCH_CLI_CONCURRENCY") or DEFAULT_CONCURRENCY)))
    except ValueError:
        return DEFAULT_CONCURRENCY


def _slot(cli: str) -> asyncio.Semaphore:
    slots = _semaphores.setdefault(asyncio.get_running_loop(), {})
    if cli not in slots:
        slots[cli] = asyncio.Semaphore(concurrency())
    return slots[cli]


async def stream(
    model: CliModel,
    messages: list[dict],
    *,
    json_mode: bool = False,
    on_usage: Callable[[Usage], None] | None = None,
) -> AsyncIterator[str]:
    """Text as the CLI produces it. Raises LLMError; never switches to another model."""
    cli = model.cli
    check_model(cli, model.model, model.effort)
    turn = build_turn(messages, model=model.model, effort=model.effort, json_mode=json_mode)
    async with _slot(cli):
        try:
            installed = await asyncio.to_thread(discovery.find, cli)
            if installed is None:
                raise discovery.not_found(cli)
            events = status.ADAPTERS[cli].stream(installed, turn, TIMEOUTS)
            async with aclosing(events):
                async for event in events:
                    if isinstance(event, Text):
                        yield event.text
                    elif isinstance(event, Limits):
                        status.note_limits(cli, event)
                    elif on_usage is not None:
                        on_usage(event)
        except LLMError as exc:
            if exc.kind == "rate_limit" and exc.resets_at is None:
                exc.resets_at = status.limit_reset(cli)
            status.note_failure(cli, exc)
            raise
        status.note_success(cli)


async def configure(cli: str, **changes: str | None) -> None:
    """Save a custom ``path`` and/or ``config_dir``; None removes one.

    Raises LLMError when a value is not usable; then nothing is saved.
    """
    clean = {key: (value or "").strip() or None for key, value in changes.items()}
    if clean.get("path"):
        installed = await asyncio.to_thread(discovery.custom, cli, clean["path"])
        await discovery.version(installed)  # it has to say that it is this CLI
        clean["path"] = str(installed.path)
    if clean.get("config_dir"):
        folder = await asyncio.to_thread(discovery.check_config_dir, cli, clean["config_dir"])
        clean["config_dir"] = str(folder)
    if clean:
        await asyncio.to_thread(discovery.save_config, cli, **clean)
        status.reset_cache(cli)


def stronger(model: CliModel) -> CliModel | None:
    """A stronger model of the same CLI, or None. Uses what is known; starts nothing."""
    return presets.stronger(model, status.known_models(model.cli))


async def shutdown() -> None:
    """End every child process and remove the temporary files."""
    await status.close()
    await process.shutdown()
    remove_scratch()


__all__ = ["CliModel", "Usage", "concurrency", "configure", "shutdown", "status", "stream", "stronger"]
