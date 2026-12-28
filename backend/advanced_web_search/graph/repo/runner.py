"""
Repo-search run lifecycle + SSE bridge.

``run_repo_stream(search_id)`` drives a single repo-discovery run to completion,
yielding the custom event frames the nodes emit. Much slimmer than the research
runner: the flow is linear + loopless + no-HITL, so there is NO checkpointer, no
PAUSED/resume branch, and no ``aget_state`` — every run is FRESH. Keeps the
proven cooperative-cancel + per-run LLM cost accounting.
"""

from __future__ import annotations

import asyncio
import json
from typing import AsyncIterator

from ... import config, github
from ...config import get_settings
from ...db import repositories
from ...llm.provider import begin_cost_capture, reset_cost_capture
from ..events import begin_run, end_run, failure_frame
from .builder import get_repo_graph
from .state import initial_state

# search_id -> asyncio.Event, set by cancel() to interrupt an in-flight stream.
_CANCEL_EVENTS: dict[int, "asyncio.Event"] = {}

# search_ids with a graph run currently streaming in THIS process. Single-flight
# guard: this flow has no checkpointer, so a second concurrent open (SSE
# reconnect / second tab) must NOT start a second graph run from START (which
# would double the GitHub fan-out, race the card delete+insert, and double-count
# cost). A reconnect that arrives while a run is in flight reports "running" and
# returns; once the run leaves this set a later reconnect may safely re-run.
_IN_FLIGHT: set[int] = set()


def _cancel_key(search_id: int) -> str:
    return f"repo_cancel:{search_id}"


def is_cancelled(search_id: int) -> bool:
    try:
        return bool(repositories.get_setting(_cancel_key(search_id)))
    except Exception:
        return False


def _public_cost(acc: dict) -> dict:
    return {
        "prompt_tokens": int(acc.get("prompt_tokens", 0) or 0),
        "completion_tokens": int(acc.get("completion_tokens", 0) or 0),
        "total_tokens": int(acc.get("total_tokens", 0) or 0),
        "cost_usd": round(float(acc.get("cost_usd", 0.0) or 0.0), 6),
        "calls": int(acc.get("calls", 0) or 0),
    }


def _effective_repo_config(mode: str, authed: bool) -> dict:
    """Resolve breadth knobs: preset -> persisted override -> keyless clamp."""
    settings = get_settings()
    depth = repositories.get_setting("repo_depth") or settings.repo_depth
    try:
        preset = config.repo_preset(depth)
    except Exception:
        preset = {}

    def _pick(key: str, fallback):
        v = repositories.get_setting(f"repo_{key}")
        if v is not None:
            return v
        if key in preset and preset[key] is not None:
            return preset[key]
        return fallback

    cfg = {
        "max_candidates": int(_pick("max_candidates", settings.repo_max_candidates)),
        "top_n": int(_pick("top_n", settings.repo_top_n)),
        "enrich_top_k": int(_pick("enrich_top_k", settings.repo_enrich_top_k)),
        "query_variants": int(_pick("query_variants", 3)),
        "comparison_enabled": bool(preset.get("comparison", True)),
    }

    # Keyless GitHub: clamp the fan-out low so one search can't exhaust the tight
    # keyless budget (Search 10/min, core REST 60/hr).
    if not authed:
        caps = config.REPO_KEYLESS_CAPS
        cfg["max_candidates"] = min(cfg["max_candidates"], caps["max_candidates"])
        cfg["enrich_top_k"] = min(cfg["enrich_top_k"], caps["enrich_top_k"])
    return cfg


async def run_repo_stream(search_id: int) -> AsyncIterator[dict]:
    search = await asyncio.to_thread(repositories.get_repo_search, search_id, False)
    if not search:
        yield {"type": "error", "run_id": search_id, "data": {"message": "search not found"}}
        return

    # A cancelled search is terminal (reconnect-safe short-circuit).
    if search.get("status") == "cancelled" or await asyncio.to_thread(is_cancelled, search_id):
        await asyncio.to_thread(repositories.set_repo_search_status, search_id, "cancelled")
        yield {"type": "run_finished", "run_id": search_id, "data": {"status": "cancelled"}}
        return

    # Already finished: this flow has NO checkpoint, so re-opening the stream
    # would otherwise RE-RUN the whole search (double GitHub fan-out). Searches
    # are single-use (like runs) — a new query mints a new search. Report the
    # terminal status and let the client load cards from the detail endpoint.
    if search.get("status") in ("done", "error"):
        yield {"type": "run_finished", "run_id": search_id,
               "data": {"status": search.get("status")}}
        return

    mode = search.get("mode", "search")
    ui_language = search.get("ui_language", "tr")
    query = search.get("query") or ""
    try:
        filters = json.loads(search.get("filters")) if search.get("filters") else {}
        if not isinstance(filters, dict):
            filters = {}
    except Exception:
        filters = {}

    authed = github.has_github_token()

    # Single-flight: a run for this search is already streaming — don't start a
    # second concurrent graph run. Report running and stop; the client reconnects
    # and the terminal guard serves cards once the in-flight run finishes.
    if search_id in _IN_FLIGHT:
        yield {"type": "run_started", "run_id": search_id,
               "data": {"mode": mode, "authed": authed, "already_running": True}}
        return

    cfg = await asyncio.to_thread(_effective_repo_config, mode, authed)

    graph = get_repo_graph()
    run_cfg = {"recursion_limit": 50}  # no checkpointer -> no configurable.thread_id

    inp = initial_state(
        search_id=search_id, mode=mode, ui_language=ui_language, query=query,
        filters=filters, authed=authed,
        max_candidates=cfg["max_candidates"], top_n=cfg["top_n"],
        enrich_top_k=cfg["enrich_top_k"], query_variants=cfg["query_variants"],
        comparison_enabled=cfg["comparison_enabled"],
    )
    await asyncio.to_thread(repositories.set_repo_search_status, search_id, "running")
    # A repo run is single-pass; a re-run (reconnect) restarts from START, so zero
    # the cost first — add_repo_search_cost then accumulates only THIS run's spend.
    await asyncio.to_thread(repositories.reset_repo_search_cost, search_id)
    _IN_FLIGHT.add(search_id)
    yield {"type": "run_started", "run_id": search_id,
           "data": {"mode": mode, "authed": authed}}
    iterator = graph.astream(inp, run_cfg, stream_mode="custom")

    cost_acc = begin_cost_capture()
    begin_run(search_id)
    cancel_event = asyncio.Event()
    _CANCEL_EVENTS[search_id] = cancel_event
    if await asyncio.to_thread(is_cancelled, search_id):
        cancel_event.set()
    cancel_wait = asyncio.ensure_future(cancel_event.wait())

    cancelled = False
    nxt = None
    try:
        while True:
            nxt = asyncio.ensure_future(iterator.__anext__())
            await asyncio.wait({nxt, cancel_wait}, return_when=asyncio.FIRST_COMPLETED)
            if not nxt.done():
                nxt.cancel()
                try:
                    await nxt
                except BaseException:
                    pass
                cancelled = True
                break
            try:
                ev = nxt.result()
            except StopAsyncIteration:
                break
            yield ev
            if cancel_event.is_set():
                cancelled = True
                break
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        frame = failure_frame(search_id, exc)
        await asyncio.to_thread(
            repositories.set_repo_search_status, search_id, "error", frame["data"]["message"]
        )
        try:
            if isinstance(cost_acc, dict) and (cost_acc.get("calls") or 0) > 0:
                await asyncio.to_thread(repositories.add_repo_search_cost, search_id, cost_acc)
        except Exception:
            pass
        yield frame
        return
    finally:
        cancel_wait.cancel()
        if nxt is not None and not nxt.done():
            nxt.cancel()
            try:
                await nxt
            except BaseException:
                pass
        try:
            await iterator.aclose()
        except Exception:
            pass
        if _CANCEL_EVENTS.get(search_id) is cancel_event:
            _CANCEL_EVENTS.pop(search_id, None)
        # Leave the single-flight set so a later reconnect may re-run if this run
        # was interrupted (client disconnect) before the finalizer marked it done.
        _IN_FLIGHT.discard(search_id)
        reset_cost_capture()
        end_run()

    # Persist + surface this run's LLM token/cost.
    if isinstance(cost_acc, dict) and (cost_acc.get("calls") or 0) > 0:
        total = cost_acc
        try:
            await asyncio.to_thread(repositories.add_repo_search_cost, search_id, cost_acc)
            row = await asyncio.to_thread(repositories.get_repo_search, search_id, False)
            if row:
                ti = int(row.get("tokens_in") or 0)
                to = int(row.get("tokens_out") or 0)
                total = {
                    "prompt_tokens": ti, "completion_tokens": to,
                    "total_tokens": ti + to,
                    "cost_usd": float(row.get("cost_usd") or 0.0),
                    "calls": int(row.get("llm_calls") or 0),
                }
        except Exception:
            total = cost_acc
        yield {"type": "run_cost", "run_id": search_id, "node": "finalizer",
               "data": {"cost": _public_cost(total)}}

    if cancelled or await asyncio.to_thread(is_cancelled, search_id):
        await asyncio.to_thread(repositories.set_repo_search_status, search_id, "cancelled")
        yield {"type": "run_finished", "run_id": search_id, "data": {"status": "cancelled"}}
        return

    # The finalizer node already marked status=done + emitted repo_finished.


async def cancel(search_id: int) -> None:
    await asyncio.to_thread(repositories.set_setting, _cancel_key(search_id), True)
    await asyncio.to_thread(repositories.set_repo_search_status, search_id, "cancelled")
    ev = _CANCEL_EVENTS.get(search_id)
    if ev is not None:
        ev.set()
