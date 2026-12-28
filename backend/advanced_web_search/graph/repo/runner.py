"""
Repo searches: what a search does and which states it goes through.

    created -> running -> done | error | cancelled;  resume: error -> created

Slimmer than ``graph/runner.py``: the flow is linear, needs no approval and has
no checkpoints, so "resume" runs the (short) search again from the start.
"""

from __future__ import annotations

import asyncio
import json
import logging
import traceback
from typing import Any, AsyncIterator, Optional

from ... import config, github
from ...config import get_settings
from ...db import repositories
from ...llm.errors import LLMError, redact
from ...llm.provider import begin_cost_capture, use_run_llm
from ..events import begin_run, failure_frame
from ..run_manager import (
    CostMeter,
    Driver,
    Job,
    RunNotFoundError,
    RunStateError,
    load_json,
    manager,
    queued_frame,
)
from .builder import get_repo_graph
from .state import initial_state

log = logging.getLogger("advanced_web_search.runs")

ACTIVE = ("created", "running")
INTERRUPTED = "The app was closed while this search was in progress."


def _breadth(depth: Optional[str], authed: bool) -> dict:
    """Resolve breadth knobs: preset -> persisted override -> keyless clamp."""
    settings = get_settings()
    preset = config.repo_preset(
        depth or repositories.get_setting("repo_depth") or settings.repo_depth
    )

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


async def _drive(job: Job) -> None:
    search_id = job.id
    if not await asyncio.to_thread(
        repositories.transition_repo_search, search_id, "running", allowed=("created",)
    ):
        return  # cancelled while it was queued
    search = await asyncio.to_thread(repositories.get_repo_search, search_id, False)
    authed = github.has_github_token()

    begin_run(search_id)
    meter = CostMeter(
        begin_cost_capture(),
        lambda cost: repositories.add_repo_search_cost(search_id, cost),
        lambda: repositories.get_repo_search(search_id, False),
        job.publish, search_id,
    )
    job.publish({"type": "run_started", "run_id": search_id,
                 "data": {"mode": search["mode"], "authed": authed}})
    final = None
    try:
        own = load_json(search["config"])
        use_run_llm(own.get("active_llm"))
        inp = initial_state(
            search_id=search_id, mode=search["mode"], ui_language=search["ui_language"],
            query=search["query"] or "", filters=load_json(search["filters"]), authed=authed,
            **await asyncio.to_thread(_breadth, own.get("depth"), authed),
        )
        async for frame in get_repo_graph().astream(
            inp, {"recursion_limit": 50}, stream_mode="custom"
        ):
            if frame["type"] == "repo_finished":
                final = frame  # last, after the cost
                continue
            job.publish(frame)
            if frame["type"] == "node_started":
                await meter.save()
        await meter.save()
    except asyncio.CancelledError:
        await meter.save()
        raise
    except Exception as exc:
        await meter.save()
        final = failure_frame(search_id, exc)
        if not isinstance(exc, LLMError):
            log.error("repo search %s failed:\n%s", search_id,
                      redact("".join(traceback.format_exception(exc))))
        if not await asyncio.to_thread(
            repositories.transition_repo_search, search_id, "error", allowed=("running",),
            error=final["data"]["message"],
        ):
            final = None
    if final := final or await _state_frame(search_id):
        job.publish(final)


async def _stopped(job: Job) -> None:
    if job.stop_reason == "delete":
        return
    if job.stop_reason == "shutdown":
        await asyncio.to_thread(_mark_interrupted, job.id)
    if frame := await _state_frame(job.id):
        job.publish(frame)


def _mark_interrupted(search_id: int) -> bool:
    return repositories.transition_repo_search(
        search_id, "error", allowed=ACTIVE, error=INTERRUPTED
    )


async def _state_frame(search_id: int) -> Optional[dict]:
    """The event that corresponds to the search's stored status."""
    search = await asyncio.to_thread(repositories.get_repo_search, search_id, False)
    if search is None:
        return None
    status = search["status"]
    if status == "error":
        return {"type": "error", "run_id": search_id, "data": {"message": search["error"]}}
    if status in ("done", "cancelled"):
        return {"type": "repo_finished" if status == "done" else "run_finished",
                "run_id": search_id, "node": "finalizer", "data": {"status": status}}
    if status == "created":
        return queued_frame(search_id)
    return {"type": "status", "run_id": search_id, "data": {"status": status}}


DRIVER = Driver("repo", _drive, _stopped, _state_frame)


# --------------------------------------------------------------------------- #
# What the API does with searches
# --------------------------------------------------------------------------- #

async def _require(search_id: int) -> dict:
    search = await asyncio.to_thread(repositories.get_repo_search, search_id, False)
    if search is None:
        raise RunNotFoundError("search not found")
    return search


async def _refuse(search_id: int, action: str) -> RunStateError:
    status = (await _require(search_id))["status"]
    return RunStateError(f"Cannot {action} a search that is {status}.")


def start(search_id: int) -> None:
    """Start (or queue) a search that is ``created``."""
    manager.submit(DRIVER, search_id)


_KEEP = object()


async def resume(search_id: int, active_llm: Any = _KEEP) -> None:
    """Run a failed search again; ``active_llm`` as in ``graph.runner.resume``."""
    search = await _require(search_id)
    own = None
    if active_llm is not _KEEP:
        own = json.dumps({**load_json(search["config"]), "active_llm": active_llm})
    if not await asyncio.to_thread(
        repositories.transition_repo_search, search_id, "created", allowed=("error",), config=own
    ):
        raise await _refuse(search_id, "run again")
    await manager.submit_again(DRIVER, search_id)


async def cancel(search_id: int) -> None:
    await _require(search_id)
    if not await asyncio.to_thread(
        repositories.transition_repo_search, search_id, "cancelled", allowed=ACTIVE
    ):
        raise await _refuse(search_id, "cancel")
    await manager.stop("repo", search_id, "cancel")
    frame = await _state_frame(search_id)
    last = await asyncio.to_thread(repositories.last_event, "repo", search_id)
    if frame and (last is None or last["type"] != frame["type"]):
        await manager.record("repo", search_id, frame)


async def delete(search_id: int) -> None:
    """Stop the search and delete everything it produced."""
    await asyncio.to_thread(repositories.transition_repo_search, search_id, "cancelled",
                            allowed=(*ACTIVE, "error"))
    await manager.stop("repo", search_id, "delete")
    await asyncio.to_thread(repositories.delete_repo_search, search_id)


async def follow(search_id: int, after: int = 0) -> AsyncIterator[dict]:
    """The search's events after ``after``: stored ones, then live ones."""
    async for row in manager.follow(DRIVER, search_id, after):
        yield row


async def run_repo_stream(search_id: int) -> AsyncIterator[dict]:
    """Start a ``created`` search and yield its decoded events until it settles."""
    search = await asyncio.to_thread(repositories.get_repo_search, search_id, False)
    if search and search["status"] == "created" and manager.job("repo", search_id) is None:
        start(search_id)
    async for row in follow(search_id):
        yield json.loads(row["payload"])


async def recover() -> None:
    """At startup: searches that were in progress when the process ended failed."""
    for search_id in await asyncio.to_thread(
        repositories.run_ids_with_status, ACTIVE, repo=True
    ):
        await asyncio.to_thread(_mark_interrupted, search_id)
        await manager.record("repo", search_id, await _state_frame(search_id))
