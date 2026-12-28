"""
Cross-encoder reranker (fastembed ONNX backend, CPU, no torch).

A lazy singleton model is loaded on first use with a fallback chain of model
ids. If every candidate model fails to load, the reranker degrades to a
"lexical" mode that scores by shared words (callers still get one score per
doc) and tries again later. Nothing here ever raises to the caller: on any failure we log and
degrade.

All work is CPU-bound, so async callers use `arerank` (runs in a thread).
"""

from __future__ import annotations

import asyncio
import logging
import math
import re
import threading
from typing import Optional

from ..config import get_settings
from ..utils.text import fold_text
from .loading import Cooldown, load_first

log = logging.getLogger("advanced_web_search.reranker")

# Fallback chain tried after the configured model. fastembed-supported,
# multilingual-first then smaller English models.
# The default model is missing on purpose: its licence is non-commercial, and somebody
# who configured another one must not get it by accident.
_FALLBACK_MODELS: list[str] = [
    "BAAI/bge-reranker-base",
    "Xenova/ms-marco-MiniLM-L-6-v2",
]

_model = None
_mode: Optional[str] = None          # "cross_encoder" | "lexical" | None (unloaded)
_model_id: Optional[str] = None
_lock = threading.Lock()
_cooldown = Cooldown()
_WORDS = re.compile(r"\w+", re.UNICODE)


def _candidate_models() -> list[str]:
    """Configured model first, then the fallback chain (deduped, order kept)."""
    try:
        configured = get_settings().rerank_model
    except Exception:
        configured = None
    ordered: list[str] = []
    for m in [configured, *_FALLBACK_MODELS]:
        if m and m not in ordered:
            ordered.append(m)
    return ordered


def _load(download: bool = True):
    """Lazy singleton load. Without a model the mode is "lexical" until the next try."""
    global _model, _mode, _model_id
    if _mode == "cross_encoder" or (_mode is not None and _cooldown.active):
        return _model, _mode
    with _lock:
        if _mode == "cross_encoder" or (_mode is not None and _cooldown.active):
            return _model, _mode
        cache_dir = str(get_settings().model_cache_path)
        try:
            from fastembed.rerank.cross_encoder import TextCrossEncoder

            loaded = load_first(
                _candidate_models(),
                lambda model_id, local: TextCrossEncoder(
                    model_name=model_id, cache_dir=cache_dir, local_files_only=local
                ),
                download=download,
            )
        except Exception as exc:
            log.warning("fastembed TextCrossEncoder unavailable: %s", exc)
            loaded = None
        if loaded is None and not download:
            return None, "lexical"  # not a failure: the next caller may download it
        if loaded is None:
            log.warning("no reranker model could be loaded; ranking by shared words")
            _cooldown.start()
            _model, _mode, _model_id = None, "lexical", None
        else:
            _cooldown.clear()
            _model, _model_id = loaded
            _mode = "cross_encoder"
            log.info("reranker loaded: %s", _model_id)
        return _model, _mode


_STEM = 5  # leading letters compared; copes with inflected (e.g. Turkish) words


def lexical_scores(query: str, docs: list[str]) -> list[float]:
    """Share of the query's words found in each doc, rare words counting more."""
    wanted = {w[:_STEM] for w in _WORDS.findall(fold_text(query)) if len(w) > 2}
    if not wanted:
        return [0.0] * len(docs)
    found = [wanted & {w[:_STEM] for w in _WORDS.findall(fold_text(d))} for d in docs]
    weight = {
        w: math.log(1 + len(docs) / (1 + sum(1 for f in found if w in f))) for w in wanted
    }
    total = sum(weight.values()) or 1.0
    return [sum(weight[w] for w in f) / total for f in found]


def rerank(query: str, docs: list[str]) -> list[float]:
    """Return one raw relevance score per doc (higher = better). Never raises.

    Without a model the scores come from :func:`lexical_scores`; docs that share
    nothing with the query tie, so a stable sort keeps the caller's order.
    """
    if not docs:
        return []

    try:
        model, mode = _load()
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("reranker load raised: %s", exc)
        model, mode = None, "lexical"

    if mode == "cross_encoder" and model is not None:
        try:
            scores = list(model.rerank(query or "", list(docs)))
            if len(scores) == len(docs):
                return [float(s) for s in scores]
            log.warning("reranker returned %d scores for %d docs", len(scores), len(docs))
        except Exception as exc:
            log.warning("reranker.rerank failed: %s", exc)
    return lexical_scores(query, docs)


def current_mode() -> Optional[str]:
    """The reranker's current mode WITHOUT forcing a load.

    Returns "cross_encoder" | "lexical" | None (never loaded yet). Read this
    AFTER a rerank call to know whether the dominant relevance signal actually
    came from a cross-encoder or silently degraded to shared words, which
    downstream gates should be told. Pure read of the module global; never raises, never
    triggers a model download (so a test that fakes ``rerank`` sees None here,
    not a real load).
    """
    return _mode


async def arerank(query: str, docs: list[str]) -> list[float]:
    """Async wrapper around `rerank` (runs the CPU-bound model in a thread)."""
    try:
        return await asyncio.to_thread(rerank, query, docs)
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("arerank failed: %s", exc)
        return [0.0] * len(docs)


def is_loaded() -> bool:
    """Whether the cross-encoder is resident (peek; never triggers a load)."""
    return _mode == "cross_encoder"


def load(download: bool = True) -> bool:
    """Load (and on first use download) the model. False when there is none; blocks."""
    try:
        return _load(download)[1] == "cross_encoder"
    except Exception as exc:
        log.warning("reranker load failed: %s", exc)
        return False


def warm_up() -> bool:
    """Trigger model download/load ahead of first run. Returns True if a real
    cross-encoder is available (lexical mode counts as a non-fatal False)."""
    try:
        _model_obj, mode = _load()
        if mode != "cross_encoder":
            return False
        # exercise the path once so weights are fully materialized
        rerank("warm up", ["advanced-web-search reranker warm-up document"])
        return True
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("reranker warm_up failed: %s", exc)
        return False
