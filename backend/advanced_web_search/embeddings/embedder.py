"""
Local multilingual embeddings (intfloat/multilingual-e5-large by default).

Default backend is fastembed (ONNX, CPU, no torch -> small install). Setting
`use_torch_models=True` switches to sentence-transformers. The model is loaded
lazily on first use and cached in the data dir. All calls are CPU-bound, so
async callers use the `aembed_*` wrappers (run in a thread).

Resilience: if the configured model can't be loaded (e.g. a fastembed version
dropped it — bge-m3 is no longer supported), we fall back to a known-supported
1024-dim multilingual model instead of disabling vector search entirely. e5
models are trained with "query:" / "passage:" prefixes, applied automatically.
"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Optional

from ..config import get_settings
from .loading import Cooldown, load_first

log = logging.getLogger("advanced_web_search.embedder")

# Tried after the configured model. fastembed-supported, 1024-dim (to match the
# default ``embed_dim`` / vec0 table), multilingual first then an English 1024.
_FALLBACK_MODELS: list[str] = [
    "intfloat/multilingual-e5-large",
    "BAAI/bge-large-en-v1.5",
]

_model = None
_backend: Optional[str] = None
_model_id: Optional[str] = None
_lock = threading.Lock()
_cooldown = Cooldown()

# Content-hash cache: the same chunk/query text is embedded repeatedly across a
# run (the verifier re-embeds source passages every iteration; a re-synthesis
# re-embeds the same sub-question; identical chunks recur). Embedding is the
# slowest CPU step, so memoize by (model_id, exact text). Bounded FIFO so a long
# session can't grow it without limit; a cache miss just embeds as before, so a
# race only costs a recompute (never a wrong vector).
_CACHE_MAX = 8192
_cache: dict[str, list[float]] = {}
_cache_lock = threading.Lock()


def _cache_get(key: str) -> Optional[list[float]]:
    return _cache.get(key)


def _cache_put(key: str, vec: list[float]) -> None:
    with _cache_lock:
        if len(_cache) >= _CACHE_MAX:
            # drop the oldest insertion (dicts preserve insertion order)
            try:
                del _cache[next(iter(_cache))]
            except (StopIteration, KeyError):
                pass
        _cache[key] = vec


def _candidate_models() -> list[str]:
    """Configured model first, then the fallback chain (deduped, order kept)."""
    try:
        configured = get_settings().embed_model
    except Exception:
        configured = None
    ordered: list[str] = []
    for m in [configured, *_FALLBACK_MODELS]:
        if m and m not in ordered:
            ordered.append(m)
    return ordered


def _load():
    global _model, _backend, _model_id
    if _model is not None:
        return _model, _backend
    if _cooldown.active:
        return None, None
    with _lock:
        if _model is not None:
            return _model, _backend
        if _cooldown.active:  # another thread just tried
            return None, None
        settings = get_settings()
        cache_dir = str(settings.model_cache_path)

        # Optional sentence-transformers backend (opt-in). Falls through to
        # fastembed on any failure so a missing torch install is non-fatal.
        if settings.use_torch_models:
            try:
                from sentence_transformers import SentenceTransformer

                _model = SentenceTransformer(settings.embed_model, cache_folder=cache_dir)
                _backend = "st"
                _model_id = settings.embed_model
                return _model, _backend
            except Exception as exc:
                log.warning("sentence-transformers load failed, trying fastembed: %s", exc)

        try:
            from fastembed import TextEmbedding

            loaded = load_first(
                _candidate_models(),
                lambda model_id, local: TextEmbedding(
                    model_name=model_id, cache_dir=cache_dir, local_files_only=local
                ),
            )
        except Exception as exc:
            log.warning("fastembed is not usable: %s", exc)
            loaded = None
        if loaded is None:
            # Leave _model None so callers degrade to lexical-only search.
            log.warning("no embedding model could be loaded; vector search disabled")
            _cooldown.start()
            return None, None
        _model, _model_id = loaded
        _backend = "fastembed"
        _cooldown.clear()
        log.info("embedder loaded: %s", _model_id)
        return _model, _backend


def _is_e5() -> bool:
    """e5 models need 'query:' / 'passage:' prefixes for good similarity."""
    return bool(_model_id and "e5" in _model_id.lower())


def _embed_raw(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    model, backend = _load()
    if model is None:
        return []

    # Resolve cached vectors first; only embed the misses, then refill the cache.
    prefix = f"{_model_id or backend}:"
    out: list[Optional[list[float]]] = [None] * len(texts)
    miss_idx: list[int] = []
    miss_txt: list[str] = []
    for i, t in enumerate(texts):
        hit = _cache_get(prefix + t)
        if hit is not None:
            out[i] = hit
        else:
            miss_idx.append(i)
            miss_txt.append(t)

    if miss_txt:
        if backend == "st":
            arr = model.encode(miss_txt, normalize_embeddings=True, show_progress_bar=False)
            vecs = [list(map(float, v)) for v in arr]
        else:
            # fastembed returns a generator of numpy arrays
            vecs = [list(map(float, v)) for v in model.embed(miss_txt)]
        for j, vec in zip(miss_idx, vecs):
            out[j] = vec
            _cache_put(prefix + texts[j], vec)

    # Contract: return exactly one vector per input, in order. If the backend
    # short-returned (a still-None slot), signal total failure with [] rather
    # than a silently shortened, positionally-misaligned list — callers already
    # treat [] / a length mismatch as "embeddings unavailable" and degrade.
    if any(v is None for v in out):
        return []
    return out  # type: ignore[return-value]


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed documents/passages."""
    if not texts:
        return []
    _load()  # resolve _model_id before deciding on prefixes
    if _is_e5():
        texts = [f"passage: {t}" for t in texts]
    return _embed_raw(texts)


def embed_query(text: str) -> list[float]:
    """Embed a search query (e5 uses a distinct 'query:' prefix)."""
    if not text:
        return []
    _load()
    payload = f"query: {text}" if _is_e5() else text
    out = _embed_raw([payload])
    return out[0] if out else []


async def aembed_texts(texts: list[str]) -> list[list[float]]:
    return await asyncio.to_thread(embed_texts, texts)


async def aembed_query(text: str) -> list[float]:
    return await asyncio.to_thread(embed_query, text)


def is_loaded() -> bool:
    """Whether an embedding model is already resident (peek; never triggers a load).

    Lets callers (graph nodes) warn the UI before a first-use load that may
    download weights from HuggingFace (~2.3 GB) — without forcing the load
    themselves. ``False`` means the next embed call will load (and possibly
    download) the model.
    """
    return _model is not None


def load() -> bool:
    """Load (and on first use download) the model. False when there is none; blocks."""
    try:
        return _load()[0] is not None
    except Exception as exc:
        log.warning("embedder load failed: %s", exc)
        return False


def warm_up() -> bool:
    """Trigger model download/load ahead of first run. Returns True on success."""
    try:
        return bool(embed_texts(["advanced-web-search warm-up"]))
    except Exception:
        return False
