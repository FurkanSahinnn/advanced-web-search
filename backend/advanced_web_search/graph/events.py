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
    err = exc if isinstance(exc, LLMError) else from_exception(exc)
    warn(err.kind, f"{err.message} {note}".strip(), node=node, provider=err.provider, note=note)


def warn(
    kind: str, message: str, *, node: Optional[str] = None, provider: str = "", note: str = ""
) -> None:
    """Tell the UI, once per run, that the run goes on with less than planned.

    Besides the LLM error kinds, ``kind`` is "budget", "embeddings", "reranker",
    "retracted" (the report cites retracted work) or "scope" (its limits left few sources).
    """
    ctx = _RUN_CTX.get()
    key = (kind, provider, note)
    if ctx is None or key in ctx["warned"]:
        return
    ctx["warned"].add(key)
    _write({
        "type": "llm_warning",
        "run_id": ctx["run_id"],
        "node": node,
        "message": message,
        "data": {"kind": kind, "message": message, "provider": provider},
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
