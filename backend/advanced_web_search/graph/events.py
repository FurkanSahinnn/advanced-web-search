"""
Streaming helper for graph nodes.

Nodes call `emit(...)` to push a ResearchEvent-shaped frame to the UI.
Frames travel over LangGraph's custom stream channel; the API layer
(graph.astream(stream_mode="custom")) forwards them as SSE. If called
outside a streaming run context, emit() is a safe no-op.
"""

from __future__ import annotations

import contextvars
from typing import Any, Optional

from ..llm.errors import LLMError, from_exception
from ..models.schemas import EventType

# The run being streamed plus the warnings it already showed. Installed by the
# runners before they drive the graph; node tasks inherit it. Lets the LLM layer
# report on a run without having its id passed through every chat() call.
_RUN_CTX: contextvars.ContextVar[Optional[dict]] = contextvars.ContextVar(
    "aws_run_events", default=None
)


def begin_run(run_id: int) -> None:
    _RUN_CTX.set({"run_id": run_id, "warned": set()})


def end_run() -> None:
    _RUN_CTX.set(None)


def warn_llm(exc: BaseException, *, node: Optional[str] = None, note: str = "") -> None:
    """Tell the UI that a model call failed but the run goes on.

    A fan-out hits the same failure many times, so each (kind, provider, note) is
    reported once per run. No-op outside a run.
    """
    ctx = _RUN_CTX.get()
    if ctx is None:
        return
    err = exc if isinstance(exc, LLMError) else from_exception(exc)
    key = (err.kind, err.provider, note)
    if key in ctx["warned"]:
        return
    ctx["warned"].add(key)
    message = f"{err.message} {note}".strip()
    _write({
        "type": "llm_warning",
        "run_id": ctx["run_id"],
        "node": node,
        "message": message,
        "data": {"kind": err.kind, "message": message, "provider": err.provider},
    })


def failure_frame(run_id: int, exc: BaseException) -> dict:
    """The ``error`` frame that ends a run; its message is safe to store."""
    err = from_exception(exc)
    return {
        "type": "error",
        "run_id": run_id,
        "data": {
            "message": err.message, "kind": err.kind,
            "provider": err.provider, "resets_at": err.resets_at,
        },
    }


def emit(
    type: EventType,
    run_id: int,
    *,
    node: Optional[str] = None,
    message: Optional[str] = None,
    **data: Any,
) -> None:
    _write({
        "type": type,
        "run_id": run_id,
        "node": node,
        "message": message,
        "data": data,
    })


def _write(frame: dict) -> None:
    try:
        from langgraph.config import get_stream_writer

        writer = get_stream_writer()
    except Exception:
        writer = None
    if writer is None:
        return
    try:
        writer(frame)
    except Exception:
        pass


def model_load_pending(kind: str) -> Optional[str]:
    """Return a user-facing 'loading model' notice if ``kind``'s model is not yet
    resident (peek only — never triggers a load), else ``None``.

    ``kind`` is ``"embed"`` or ``"rerank"``. The first use of either model lazily
    loads it and, on a fresh machine, downloads weights from HuggingFace (the
    embedder is ~2.3 GB) — a multi-minute step during which a research run
    otherwise looks frozen with no progress. Nodes call this right before the
    first embed/rerank to surface a ``log`` frame explaining the wait. Fully
    defensive: any failure returns ``None`` (no notice, never raises).
    """
    try:
        if kind == "embed":
            from ..embeddings import embedder

            if embedder.is_loaded():
                return None
            return (
                "Loading embedding model (first use). If not cached this downloads "
                "~2.3 GB from HuggingFace once and can take several minutes — set "
                "HF_TOKEN for faster, rate-limit-free downloads."
            )
        if kind == "rerank":
            from ..embeddings import reranker

            if reranker.current_mode() is not None:
                return None
            return (
                "Loading reranker model (first use). If not cached this downloads "
                "~1 GB from HuggingFace once and can take a minute — set HF_TOKEN "
                "for faster, rate-limit-free downloads."
            )
    except Exception:
        return None
    return None
