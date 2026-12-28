"""
Research runs: what a run does and which states it goes through.

    created ─> running ─> done
      ^          ├─> awaiting_approval ── approve ──> created
      │          ├─> paused  (model unusable, or the app was closed)
      │          └─> error
      └── resume ── paused, error
    cancel: from created, running, awaiting_approval and paused

``created`` means "waiting for a free slot". Moving a run to another state is a
compare-and-set in the database, so concurrent requests cannot both succeed.

The graph's state is checkpointed after every step. A run that goes on (after an
approval, a pause, a crash) repeats at most the step it was in; the steps'
database writes replace what an earlier attempt left behind.

A finished run can get a second opinion (``start_second_opinion``). It stays ``done``
meanwhile; how the review is doing is stored in ``runs.second_opinion``.

The task and event machinery is in ``run_manager``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import traceback
from typing import Any, AsyncIterator, Optional

from langgraph.types import Command

from .. import config
from ..config import DEFAULT_SCORE_WEIGHTS, get_settings
from ..db import repositories
from ..llm.errors import LLMError, redact
from ..llm.provider import begin_cost_capture, effective_model_map, use_run_llm
from .builder import get_compiled_graph, release_checkpointer
from .events import begin_run, failure_frame
from .nodes.second_opinion import (
    NONE_AVAILABLE,
    STOPPED,
    choose_model,
    new_summary,
    review,
    started_frame,
    writer_model,
)
from .run_manager import (
    CostMeter,
    Driver,
    Job,
    RunNotFoundError,
    RunStateError,
    load_json,
    manager,
    queued_frame,
)
from .state import initial_state

log = logging.getLogger("advanced_web_search.runs")

CANCELLABLE = ("created", "running", "awaiting_approval", "paused")
RESUMABLE = ("paused", "error")
INTERRUPTED = "The app was closed while this run was in progress."

# Steps that build the subtopic tree anew each time they run.
_PLANNING_NODES = {"planner", "moderator", "approval"}


# --------------------------------------------------------------------------- #
# Per-run configuration
# --------------------------------------------------------------------------- #

def resolve_config(options: Optional[dict] = None) -> dict:
    """The complete settings of a new run: its own options over the saved ones.

    A depth given for the run brings its whole preset along: saved values for
    single knobs belong to the saved depth and must not shrink an "exhaustive"
    run or blow up a "quick" one.
    """
    own = {k: v for k, v in (options or {}).items() if v is not None}
    settings = get_settings()
    saved = repositories.get_setting

    depth = own.get("depth") or saved("depth") or settings.depth
    preset = config.depth_preset(depth)

    def pick(key: str, fallback: Any) -> Any:
        if key in own:
            return own[key]
        if "depth" not in own and (value := saved(key)) is not None:
            return value
        return preset[key] if preset.get(key) is not None else fallback

    def pick_saved(key: str, fallback: Any) -> Any:
        """For settings the depth has no say in."""
        if key in own:
            return own[key]
        value = saved(key)
        return fallback if value is None else value

    return {
        "depth": str(depth),
        "weights": dict(pick_saved("weights", DEFAULT_SCORE_WEIGHTS)),
        "require_approval": bool(pick_saved("require_approval", settings.require_approval)),
        "keep_threshold": float(pick_saved("keep_threshold", settings.keep_threshold)),
        "max_subtopics": int(pick("max_subtopics", settings.max_subtopics)),
        "results_per_source": int(pick("results_per_source", settings.results_per_source)),
        "max_sources_per_subtopic": int(
            pick("max_sources_per_subtopic", settings.max_sources_per_subtopic)),
        "max_research_rounds": int(pick("max_research_rounds", settings.max_research_rounds)),
        "gap_min_sources": int(pick("gap_min_sources", settings.gap_min_sources)),
        "query_variants": int(pick("query_variants", settings.query_variants)),
        "snowball": bool(pick("snowball", True)),
        "snowball_top_k": int(pick("snowball_top_k", settings.snowball_top_k)),
        "bilingual": bool(pick("bilingual", True)),
        "report_languages": config.sanitize_report_languages(own.get("report_languages")),
        "scope": own.get("scope"),
        "active_llm": own.get("active_llm"),
        "second_opinion": own.get("second_opinion"),
    }


async def _run_config(run: dict, project: dict) -> dict:
    """The run's stored settings; filled in and stored for a run without any."""
    stored = load_json(run.get("config"))
    if "depth" in stored:
        return stored
    try:
        languages = json.loads(project.get("report_languages") or "null")
    except ValueError:
        languages = None
    full = await asyncio.to_thread(resolve_config, {
        **stored, "report_languages": languages or [project.get("language") or "auto"],
    })
    await asyncio.to_thread(repositories.set_run_config, run["id"], full)
    return full


def _initial_state(run: dict, project: dict, cfg: dict) -> dict:
    return initial_state(
        project_id=project["id"],
        run_id=run["id"],
        thread_id=run["thread_id"],
        root_query=project["root_query"],
        language=project.get("language") or "auto",
        model_map=effective_model_map(),
        **{k: cfg.get(k) for k in (
            "report_languages", "weights", "require_approval", "max_subtopics",
            "results_per_source", "keep_threshold", "max_sources_per_subtopic", "depth",
            "max_research_rounds", "snowball", "snowball_top_k", "bilingual",
            "gap_min_sources", "query_variants", "scope", "second_opinion",
        )},
    )


# --------------------------------------------------------------------------- #
# Driving the graph
# --------------------------------------------------------------------------- #

async def _drive(job: Job) -> None:
    run_id = job.id
    if not await asyncio.to_thread(
        repositories.transition_run, run_id, "running", allowed=("created",)
    ):
        return  # cancelled while it was queued
    run = await asyncio.to_thread(repositories.get_run, run_id)
    project = await asyncio.to_thread(repositories.get_project, run["project_id"])
    resumed = await asyncio.to_thread(repositories.was_started, run_id)

    begin_run(run_id)
    meter = CostMeter(
        begin_cost_capture(),
        lambda cost: repositories.add_run_cost(run_id, cost),
        lambda: repositories.get_run(run_id),
        job.publish, run_id,
    )
    job.publish({"type": "run_started", "run_id": run_id, "data": {"resumed": resumed}})
    for lang in await asyncio.to_thread(repositories.unfinished_report_languages, run_id):
        job.publish({"type": "report_reset", "run_id": run_id, "node": "synthesizer",
                     "data": {"language": lang}})
    try:
        use_run_llm(load_json(run["config"]).get("active_llm"))
        try:
            state = await _advance(job, run, project, meter)
        finally:
            await release_checkpointer()
        await meter.save()
        if state == "done":
            await asyncio.to_thread(repositories.transition_run, run_id, "done",
                                    allowed=("running",))
            await _clean_up(run)
        else:
            await asyncio.to_thread(repositories.transition_run, run_id, state,
                                    allowed=("running",))
        frame = await _state_frame(run_id)
    except asyncio.CancelledError:
        await meter.save()
        raise
    except Exception as exc:
        await meter.save()
        frame = await _fail(run_id, exc)
    if frame:
        job.publish(frame)


async def _advance(job: Job, run: dict, project: dict, meter: CostMeter) -> str:
    """Run the graph until it is finished or needs a person; returns that state."""
    graph = await get_compiled_graph()
    graph_cfg = {"configurable": {"thread_id": run["thread_id"]}, "recursion_limit": 50}
    decision = json.loads(run["decision"]) if run.get("decision") else None

    started = False
    while True:
        snap = await graph.aget_state(graph_cfg)
        if not snap.values:
            inp: Any = _initial_state(run, project, await _run_config(run, project))
        elif any(task.interrupts for task in snap.tasks):
            if decision is None:
                return "awaiting_approval"
            inp, decision = Command(resume=decision), None
        elif not snap.tasks:
            return "done"
        elif started:
            raise RuntimeError(f"the graph stopped before {', '.join(snap.next)}")
        else:  # it was interrupted; None means "continue from the checkpoint"
            inp = None
            # A step that was stopped between its result and the choice of the next step
            # has stored only the former. The graph would take it for finished and end.
            if failed := [task.id for task in snap.tasks if task.error]:
                await asyncio.to_thread(repositories.delete_task_writes, run["thread_id"], failed)
                snap = await graph.aget_state(graph_cfg)
            # ``next`` lacks a step whose results are stored already: a crash came just
            # before the state after it was saved. The step is over, so its rows count.
            if snap.next:
                await _drop_unsaved_subtopics(project["id"], snap)
        started = True
        await _stream(job, graph, inp, graph_cfg, meter)


async def _stream(job: Job, graph: Any, inp: Any, graph_cfg: dict, meter: CostMeter) -> None:
    async for mode, chunk in graph.astream(inp, graph_cfg, stream_mode=["custom", "updates"]):
        if mode == "updates":
            for node, out in chunk.items():
                # These two renumber the subtopics, so the UI needs the whole tree.
                if node in ("moderator", "approval") and isinstance(out, dict) and out.get("subtopics"):
                    job.publish({"type": "plan", "run_id": job.id, "node": node, "data": {
                        "count": len(out["subtopics"]), "subtopics": _build_tree(out["subtopics"]),
                    }})
            continue
        # Published once the run really is in that state, see _drive().
        if chunk["type"] in ("run_finished", "awaiting_approval"):
            continue
        job.publish(chunk)
        if chunk["type"] == "node_started":
            await meter.save()


async def _drop_unsaved_subtopics(project_id: int, snap: Any) -> None:
    ids = {s["id"] for s in snap.values.get("subtopics") or [] if isinstance(s.get("id"), int)}
    if ids and not _PLANNING_NODES & set(snap.next):
        await asyncio.to_thread(repositories.keep_only_subtopics, project_id, ids)


async def _fail(run_id: int, exc: Exception) -> Optional[dict]:
    """Store why the run stopped; returns the frame that says so."""
    if isinstance(exc, LLMError) and exc.blocking:
        await asyncio.to_thread(
            repositories.transition_run, run_id, "paused", allowed=("running",),
            pause={"reason": exc.kind, "message": exc.message,
                   "provider": exc.provider or None, "resume_at": exc.resets_at},
        )
        return await _state_frame(run_id)
    if not isinstance(exc, LLMError):
        trace = "".join(traceback.format_exception(exc))
        log.error("run %s failed:\n%s", run_id, redact(trace))
    frame = failure_frame(run_id, exc)
    if await asyncio.to_thread(
        repositories.transition_run, run_id, "error", allowed=("running",),
        error=frame["data"]["message"],
    ):
        return frame
    return await _state_frame(run_id)


async def _clean_up(run: dict) -> None:
    """A finished run does not need its checkpoints, which can be large."""
    try:
        await asyncio.to_thread(repositories.delete_checkpoints, [run["thread_id"]])
        await asyncio.to_thread(repositories.checkpoint_wal)
    except Exception:
        log.warning("could not clean up after run %s", run["id"], exc_info=True)


async def _stopped(job: Job) -> None:
    if job.stop_reason == "delete":
        return
    if job.stop_reason == "shutdown":
        await asyncio.to_thread(_mark_interrupted, job.id)
    if frame := await _state_frame(job.id):
        job.publish(frame)


def _mark_interrupted(run_id: int) -> bool:
    return repositories.transition_run(
        run_id, "paused", allowed=("created", "running"),
        pause={"reason": "interrupted", "message": INTERRUPTED},
    )


def _build_tree(flat: list[dict]) -> list[dict]:
    by_id = {s.get("id"): {**s, "children": []} for s in flat}
    roots: list[dict] = []
    for node in by_id.values():
        parent = by_id.get(node.get("parent_id"))
        (parent["children"] if parent else roots).append(node)
    return roots


async def _state_frame(run_id: int) -> Optional[dict]:
    """The event that corresponds to the run's stored status."""
    run = await asyncio.to_thread(repositories.get_run, run_id)
    if run is None:
        return None
    status = run["status"]
    if status in ("done", "cancelled"):
        return {"type": "run_finished", "run_id": run_id, "node": "finalizer",
                "message": "Run complete" if status == "done" else None,
                "data": {"status": status}}
    if status == "error":
        return {"type": "error", "run_id": run_id, "data": {"message": run["error"]}}
    if status == "paused":
        return {"type": "run_paused", "run_id": run_id, "message": run["pause_message"], "data": {
            "reason": run["pause_reason"], "message": run["pause_message"],
            "provider": run["pause_provider"], "resume_at": run["resume_at"],
        }}
    if status == "awaiting_approval":
        rows = await asyncio.to_thread(repositories.get_subtopics, run["project_id"])
        tree = _build_tree([{**r, "approved": bool(r["approved"])} for r in rows])
        return {"type": "awaiting_approval", "run_id": run_id, "node": "approval",
                "message": "Awaiting human approval", "data": {"subtopics": tree}}
    if status == "created":
        return queued_frame(run_id)
    return {"type": "status", "run_id": run_id, "data": {"status": status}}


DRIVER = Driver("run", _drive, _stopped, _state_frame)


# --------------------------------------------------------------------------- #
# Second opinion on a finished run
# --------------------------------------------------------------------------- #

async def _drive_review(job: Job) -> None:
    run_id = job.id
    run = await asyncio.to_thread(repositories.get_run, run_id)
    if run is None:
        return
    meter = CostMeter(
        begin_cost_capture(),
        lambda cost: repositories.add_run_cost(run_id, cost),
        lambda: repositories.get_run(run_id),
        job.publish, run_id,
    )
    try:
        await review(run_id, load_json(run["second_opinion"])["model"],
                     depth=load_json(run["config"]).get("depth"), publish=job.publish,
                     announced=True)
    finally:
        await meter.save()
    if frame := await _state_frame(run_id):
        job.publish(frame)


async def _review_stopped(job: Job) -> None:
    if job.stop_reason != "delete":
        # A job cancelled before it began never got to say so itself.
        await asyncio.to_thread(repositories.fail_second_opinion, job.id, STOPPED)
        if frame := await _state_frame(job.id):
            job.publish(frame)


REVIEW_DRIVER = Driver("run", _drive_review, _review_stopped, _state_frame, pool="review")


async def start_second_opinion(run_id: int, model: Optional[str] = None) -> None:
    """Have ``model`` (or a suitable one) check the claims of a finished run."""
    run = await _require(run_id)
    if run["status"] != "done":
        raise await _refuse(run_id, "review")
    claims = await asyncio.to_thread(repositories.get_claims, run_id)
    if not any(cl["citations"] for cl in claims):
        raise RunStateError("This report has no cited claims to check.")
    if model is None:
        async def _choose() -> Optional[str]:
            use_run_llm(load_json(run["config"]).get("active_llm"))
            return await choose_model(writer_model())

        # In a task, so that the caller does not keep the run's backend.
        model = await asyncio.create_task(_choose())
        if model is None:
            raise RunStateError(NONE_AVAILABLE)
    calls = load_json(run["second_opinion"]).get("calls") or 0
    if not await asyncio.to_thread(
        repositories.begin_second_opinion, run_id, {**new_summary(model), "calls": calls}
    ):
        raise RunStateError("A second opinion on this report is already being prepared.")
    # A run is "done" a moment before its task has stored its last event. That event must
    # not come after the ones of the review.
    if (ending := manager.job("run", run_id)) is not None:
        await asyncio.wait({ending.task})
    # Before anything else, because it removes the end of the run from the event log:
    # somebody who opens the report from here on has to follow the review.
    depth = load_json(run["config"]).get("depth")
    await manager.record("run", run_id, started_frame(run_id, model, depth, claims))
    try:
        manager.submit(REVIEW_DRIVER, run_id)
    except RunStateError:
        await asyncio.to_thread(repositories.fail_second_opinion, run_id, STOPPED)
        raise


# --------------------------------------------------------------------------- #
# What the API does with runs
# --------------------------------------------------------------------------- #

async def _require(run_id: int) -> dict:
    run = await asyncio.to_thread(repositories.get_run, run_id)
    if run is None:
        raise RunNotFoundError("run not found")
    return run


async def _refuse(run_id: int, action: str) -> RunStateError:
    status = (await _require(run_id))["status"]
    return RunStateError(f"Cannot {action} a run that is {status.replace('_', ' ')}.")


def start(run_id: int) -> None:
    """Start (or queue) a run that is ``created``."""
    manager.submit(DRIVER, run_id)


async def approve(run_id: int, decision: dict) -> None:
    """Store the decision and let the run go on."""
    run = await _require(run_id)
    if not await asyncio.to_thread(
        repositories.transition_run, run_id, "created", allowed=("awaiting_approval",),
        decision=json.dumps(decision or {}, ensure_ascii=False),
    ):
        raise await _refuse(run_id, "approve")
    try:
        # So that a reload already shows the choice; the approval step applies it.
        edits = [e for e in decision.get("approved_subtopics") or [] if (e.get("id") or 0) > 0]
        kept = {e["id"] for e in edits if e.get("keep", True)}
        await asyncio.to_thread(repositories.set_subtopic_approval, run["project_id"],
                                kept, {e["id"] for e in edits} - kept)
    except Exception:
        log.warning("could not show the approval of run %s early", run_id, exc_info=True)
    await manager.submit_again(DRIVER, run_id)


_KEEP = object()


async def resume(run_id: int, active_llm: Any = _KEEP) -> None:
    """Continue a paused or failed run where it stopped.

    ``active_llm`` (a dict, or None for the saved selection) replaces the
    backend for the rest of this run; by default the run keeps what it had.
    """
    run = await _require(run_id)
    columns = {}
    if active_llm is not _KEEP:
        cfg = {**load_json(run["config"]), "active_llm": active_llm}
        columns["config"] = json.dumps(cfg, ensure_ascii=False)
    if not await asyncio.to_thread(
        repositories.transition_run, run_id, "created", allowed=RESUMABLE, **columns
    ):
        raise await _refuse(run_id, "resume")
    await manager.submit_again(DRIVER, run_id)


async def cancel(run_id: int) -> None:
    """End a run for good, whatever it is doing."""
    run = await _require(run_id)
    if not await asyncio.to_thread(
        repositories.transition_run, run_id, "cancelled", allowed=CANCELLABLE
    ):
        raise await _refuse(run_id, "cancel")
    await manager.stop("run", run_id, "cancel")
    # A run without a task has nobody to report it, and one that was just about
    # to stop by itself may have reported something else.
    frame = await _state_frame(run_id)
    last = await asyncio.to_thread(repositories.last_event, "run", run_id)
    if frame and (last is None or last["type"] != frame["type"]):
        await manager.record("run", run_id, frame)
    await _clean_up(run)


async def delete_project(project_id: int) -> None:
    """Stop the project's runs, then delete everything they produced."""
    for run_id in await asyncio.to_thread(repositories.run_ids_of_project, project_id):
        # Not resumable from here on, not even by a request arriving right now.
        await asyncio.to_thread(repositories.transition_run, run_id, "cancelled",
                                allowed=(*CANCELLABLE, "error"))
        await manager.stop("run", run_id, "delete")
    await asyncio.to_thread(repositories.delete_project, project_id)


async def follow(run_id: int, after: int = 0) -> AsyncIterator[dict]:
    """The run's events after ``after``: stored ones, then live ones."""
    async for row in manager.follow(DRIVER, run_id, after):
        yield row


async def run_stream(run_id: int) -> AsyncIterator[dict]:
    """Start a ``created`` run and yield its decoded events until it settles."""
    run = await asyncio.to_thread(repositories.get_run, run_id)
    if run and run["status"] == "created" and manager.job("run", run_id) is None:
        start(run_id)
    async for row in follow(run_id):
        yield json.loads(row["payload"])


async def recover() -> None:
    """At startup: runs that were in progress when the process ended are paused."""
    for run_id in await asyncio.to_thread(
        repositories.run_ids_with_status, ("created", "running")
    ):
        await asyncio.to_thread(_mark_interrupted, run_id)
        await manager.record("run", run_id, await _state_frame(run_id))
    await asyncio.to_thread(repositories.fail_second_opinion, None, STOPPED)
    await asyncio.to_thread(repositories.purge_checkpoints)
