"""Helpers shared by the research and the repo-discovery nodes."""

from __future__ import annotations

import asyncio
import functools
import time
from collections.abc import Awaitable, Callable, Iterable
from typing import Any

from ...config import CUSTOM_TEXT_CHARS, LOCAL_TEXT_CHARS, depth_preset, get_settings
from ...embeddings import embedder, reranker
from ...embeddings.loading import cache_size_mb
from ...llm import provider
from ..events import emit, warn


def traced(node: str) -> Callable[[Callable[..., Awaitable[dict]]], Callable[..., Awaitable[dict]]]:
    """Emit ``node_finished`` when the node returns (not when it fails or pauses)."""
    def _wrap(fn: Callable[..., Awaitable[dict]]) -> Callable[..., Awaitable[dict]]:
        @functools.wraps(fn)
        async def _run(state: dict) -> dict:
            started = time.monotonic()
            out = await fn(state)
            emit("node_finished", state["run_id"], node=node,
                 duration_ms=int((time.monotonic() - started) * 1000))
            return out

        return _run

    return _wrap


# --------------------------------------------------------------------------- #
# Model limits
# --------------------------------------------------------------------------- #

def is_local(role_or_model: str) -> bool:
    """Whether the model is served by Ollama, i.e. small and with a short context."""
    return provider.resolve(role_or_model).startswith("ollama")


def text_limit(role_or_model: str, wanted: int) -> int:
    """How many characters of quoted text a prompt for this model may carry."""
    model = provider.resolve(role_or_model)
    if model.startswith("ollama"):
        return min(wanted, LOCAL_TEXT_CHARS)
    if model.startswith("custom/"):
        return min(wanted, CUSTOM_TEXT_CHARS)
    return wanted


# --------------------------------------------------------------------------- #
# LLM call budget
# --------------------------------------------------------------------------- #

class CallBudget:
    """Counts a node's LLM calls against the run's ceiling (``max_llm_calls``).

    Optional calls ask with :meth:`allow` and are skipped, with one visible
    warning per run, once the ceiling is near. Calls the run cannot do without
    use :meth:`spend`. The node returns ``{"llm_calls": budget.spent}`` so the
    count survives in the checkpointed state.
    """

    def __init__(self, state: dict, node: str) -> None:
        self.node = node
        self.spent = 0
        self._used = int(state.get("llm_calls") or 0)
        languages = max(1, len(state.get("report_languages") or []))
        # Every further report language is written, critiqued and revised separately.
        self.limit = int(depth_preset(state.get("depth"))["max_llm_calls"]) + 4 * (languages - 1)
        if is_local("synthesizer"):
            self.limit *= 2  # smaller batches, so more of them, and no quota to protect
        # The reports, the claim extraction and one batch of checks.
        self._essential = languages + 2

    @property
    def used(self) -> int:
        # The provider's own counter also sees calls repeated for unusable JSON.
        counted = provider.current_cost() or {}
        return max(self._used + self.spent, int(counted.get("calls") or 0))

    def spend(self, calls: int = 1) -> None:
        self.spent += calls

    def fits(self, calls: int, *, keep_essential: bool = True) -> bool:
        """Whether ``calls`` more are affordable. Warns the user if not."""
        if self.used + calls + (self._essential if keep_essential else 0) <= self.limit:
            return True
        warn("budget", f"The limit of {self.limit} model calls for this run is nearly used "
             "up. Some optional quality steps are skipped.", node=self.node)
        return False

    def allow(self, calls: int = 1, *, keep_essential: bool = True) -> bool:
        """Take ``calls`` from the budget if they fit."""
        ok = self.fits(calls, keep_essential=keep_essential)
        if ok:
            self.spend(calls)
        return ok


# --------------------------------------------------------------------------- #
# Local embedding / reranking models
# --------------------------------------------------------------------------- #

_MODELS = {
    "embed": (embedder, "embedding model", "embeddings",
              "The embedding model could not be loaded. Sources are searched by words only, "
              "so matches in other wordings or languages may be missed."),
    "rerank": (reranker, "reranker model", "reranker",
               "The reranker model could not be loaded. Sources are ranked by shared words, "
               "which is less accurate."),
}
_PROGRESS_EVERY = 5.0


async def ensure_models(run_id: int, node: str, kinds: Iterable[str]) -> None:
    """Load the local models a node is about to use, reporting progress.

    The first use may download more than 2 GB, during which the run would look
    frozen. A model that cannot be loaded is reported once; callers then get the
    lexical fallback by themselves.
    """
    for kind in kinds:
        module, label, warn_kind, consequence = _MODELS[kind]
        if module.is_loaded():
            continue
        task = asyncio.ensure_future(asyncio.to_thread(module.load))
        cache = get_settings().model_cache_path
        before = await asyncio.to_thread(cache_size_mb, cache)
        started = time.monotonic()
        while True:
            done, _ = await asyncio.wait({task}, timeout=_PROGRESS_EVERY)
            if done:
                break
            elapsed = int(time.monotonic() - started)
            fetched = max(0, await asyncio.to_thread(cache_size_mb, cache) - before)
            size = f", {fetched} MB downloaded" if fetched else ""
            emit("log", run_id, node=node, message=f"loading the {label} ({elapsed} s{size})",
                 phase="model_load", model=kind, elapsed_s=elapsed, downloaded_mb=fetched)
        if task.exception() is not None or not task.result():
            warn(warn_kind, consequence, node=node)


def as_list(raw: Any, *keys: str) -> list:
    """The list in a model's JSON answer: bare, or wrapped under one of ``keys``."""
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        for key in keys:
            if isinstance(raw.get(key), list):
                return raw[key]
    return []
