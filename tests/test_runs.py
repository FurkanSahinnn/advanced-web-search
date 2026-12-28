"""Background runs: one driver, the event log, pausing, and every state change."""

from __future__ import annotations

import asyncio
import importlib
import json
import sqlite3
import threading
import time
from contextlib import closing

import pytest
from langgraph.pregel import Pregel

from advanced_web_search.config import get_settings
from advanced_web_search.db import database, repositories
from advanced_web_search.graph import builder, runner
from advanced_web_search.graph.run_manager import EventLog, RunNotFoundError, RunStateError, manager
from advanced_web_search.llm import provider
from advanced_web_search.llm.errors import LLMError

node = {
    name: importlib.import_module(f"advanced_web_search.graph.nodes.{name}")
    for name in ("planner", "moderator", "researcher", "gap", "synthesizer", "verifier")
}
LIMIT = LLMError("rate_limit", "Limit reached.", provider="claude", resets_at="2027-01-01T05:00:00Z")
ENDINGS = {"run_finished", "run_paused", "awaiting_approval", "error"}


@pytest.fixture
async def new_run(fresh_env, reset_graph):
    def _new(query="What does X do?", **options):
        options = {"require_approval": False, "depth": "quick", "report_languages": ["en"], **options}
        pid = repositories.create_project("t", query, "en")
        return repositories.create_run(pid, runner.resolve_config(options))["id"]

    yield _new
    await manager.shutdown()


@pytest.fixture
def gate(monkeypatch):
    """Makes the researcher step wait; counts how often it was entered."""
    class Gate:
        def __init__(self):
            self.entered = 0
            self.reached = asyncio.Event()
            self.open = asyncio.Event()

    g = Gate()
    real = node["researcher"].registry.search_all

    async def _search_all(*a, **kw):
        g.entered += 1
        g.reached.set()
        await g.open.wait()
        return await real(*a, **kw)

    monkeypatch.setattr(node["researcher"].registry, "search_all", _search_all)
    return g


def failing(exc):
    async def _chat(*a, **kw):
        raise exc
    return _chat


async def collect(run_id, after=0):
    return [json.loads(row["payload"]) async for row in runner.follow(run_id, after)]


async def finish(run_id):
    return [ev async for ev in runner.run_stream(run_id)]


def status(run_id):
    return repositories.get_run(run_id)["status"]


def project_of(run_id):
    return repositories.get_project(repositories.get_run(run_id)["project_id"])


def counts(run_id):
    """How many rows of each kind the run left behind."""
    pid = repositories.get_run(run_id)["project_id"]
    conn = database.get_conn()
    one = lambda sql: conn.execute(sql, (run_id,)).fetchone()[0]  # noqa: E731
    claims = repositories.get_claims(run_id)
    return {
        "subtopics": len(repositories.get_subtopics(pid)),
        "sources": len(repositories.get_sources(run_id)),
        "queries": len(repositories.get_run_queries(run_id)),
        "claims": len(claims),
        "citations": sum(len(c["citations"]) for c in claims),
        "reports": one("SELECT COUNT(*) FROM reports WHERE run_id=?"),
    }


# --------------------------------------------------------------------------- #
# One driver, many viewers
# --------------------------------------------------------------------------- #

async def test_a_run_survives_its_viewer(new_run, gate):
    run_id = new_run()
    runner.start(run_id)
    viewer = asyncio.create_task(collect(run_id))
    await gate.reached.wait()
    viewer.cancel()
    await asyncio.gather(viewer, return_exceptions=True)
    gate.open.set()
    events = await collect(run_id)
    assert status(run_id) == "done"
    assert events[-1]["type"] == "run_finished" and events[-1]["data"] == {"status": "done"}


async def test_viewers_see_the_same_events_and_one_driver_runs(new_run, gate):
    run_id = new_run()
    runner.start(run_id)
    first = asyncio.create_task(collect(run_id))
    await gate.reached.wait()
    second = asyncio.create_task(collect(run_id))  # joins in the middle
    await asyncio.sleep(0.05)
    gate.open.set()
    a, b = await asyncio.gather(first, second)
    seqs = [e["seq"] for e in a]
    assert seqs == sorted(set(seqs))
    assert [e for e in a if e["type"] != "token"] == [e for e in b if e["type"] != "token"]
    assert [e["type"] for e in a].count("run_started") == 1
    leaves = len(repositories.get_subtopics(repositories.get_run(run_id)["project_id"]))
    assert gate.entered == leaves


async def test_only_one_of_many_requests_wins(new_run, monkeypatch):
    run_id = new_run(require_approval=True)
    await finish(run_id)
    results = await asyncio.gather(
        *(runner.approve(run_id, {"approved_subtopics": []}) for _ in range(5)),
        return_exceptions=True,
    )
    assert sum(r is None for r in results) == 1
    assert sum(isinstance(r, RunStateError) for r in results) == 4
    events = await collect(run_id)
    assert status(run_id) == "done"
    assert [e["type"] for e in events].count("run_finished") == 1


async def test_starting_twice_runs_once(new_run, gate):
    run_id = new_run()
    gate.open.set()
    for _ in range(3):
        runner.start(run_id)
    events = await collect(run_id)
    assert [e["type"] for e in events].count("run_started") == 1


async def test_runs_beyond_the_limit_wait_visibly(new_run, gate):
    runs = [new_run() for _ in range(3)]
    for run_id in runs:
        runner.start(run_id)
    await gate.reached.wait()
    await asyncio.sleep(0.1)
    assert [status(r) for r in runs] == ["running", "running", "created"]
    queued = await asyncio.to_thread(repositories.read_events, "run", runs[2])
    assert [json.loads(e["payload"])["data"] for e in queued] == [{"status": "queued"}]
    gate.open.set()
    for run_id in runs:
        events = await collect(run_id)
        assert events[-1]["data"] == {"status": "done"}
    started = next(e for e in events if e["type"] == "run_started")
    assert started["data"] == {"resumed": False}


# --------------------------------------------------------------------------- #
# The event log
# --------------------------------------------------------------------------- #

async def test_replay_continues_where_the_client_is(new_run):
    run_id = new_run()
    everything = await finish(run_id)
    assert [e["seq"] for e in everything] == sorted({e["seq"] for e in everything})
    stored = await collect(run_id)
    middle = stored[len(stored) // 2]["seq"]
    assert await collect(run_id, middle) == [e for e in stored if e["seq"] > middle]
    # Nothing new: only the state is repeated, without a sequence number.
    again = await collect(run_id, stored[-1]["seq"])
    assert [(e["type"], e["seq"], e["data"]) for e in again] == [("run_finished", 0, {"status": "done"})]


async def test_a_reader_that_reconnects_all_the_time_misses_nothing(new_run, gate):
    gate.open.set()
    run_id = new_run(depth="standard")
    runner.start(run_id)
    steady = asyncio.create_task(collect(run_id))
    seen, last = [], 0
    while not seen or seen[-1]["type"] not in ENDINGS:
        async for row in runner.follow(run_id, last):
            ev = json.loads(row["payload"])
            seen.append(ev)
            last = ev["seq"]
            if len(seen) % 3 == 0:
                break  # disconnect
    assert [e for e in seen if e["type"] != "token"] == [
        e for e in await steady if e["type"] != "token"
    ]
    assert len({e["seq"] for e in seen}) == len(seen)


async def test_tokens_are_stored_in_pieces_and_dropped_with_the_report(new_run, monkeypatch):
    many = [f"w{i} " for i in range(400)]

    async def _stream(role, messages, **kw):
        for t in many:
            yield t
            await asyncio.sleep(0)

    monkeypatch.setattr(node["synthesizer"], "chat_stream", _stream)
    stored = []
    real = repositories.append_events
    monkeypatch.setattr(repositories, "append_events",
                        lambda kind, i, frames: (stored.extend(frames), real(kind, i, frames))[1])
    run_id = new_run()
    await finish(run_id)
    tokens = [e for e in stored if e["type"] == "token"]
    assert 1 <= len(tokens) < 40
    assert "".join(e["data"]["text"] for e in tokens) == "".join(many)
    types = [e["type"] for e in await collect(run_id)]
    assert "token" not in types and types.count("report") == 1
    scored = [e["data"]["source_id"] for e in await collect(run_id) if e["type"] == "source_scored"]
    assert len(scored) == len(set(scored))


async def test_the_report_is_streamed_while_it_is_written(new_run, monkeypatch):
    """The writer waits for the reader: once the report is stored, its pieces are gone."""
    read = asyncio.Event()

    async def _stream(role, messages, **kw):
        yield "First half "
        async with asyncio.timeout(20):
            await read.wait()
        yield "and second half [1]."

    monkeypatch.setattr(node["synthesizer"], "chat_stream", _stream)
    types = []
    async for event in runner.run_stream(new_run()):
        types.append(event["type"])
        if event["type"] == "token" and not read.is_set():
            assert event["data"]["text"] == "First half "
            read.set()
    assert types.index("token") < types.index("report")


async def test_token_frames_merge_only_with_their_own_text(new_run):
    run_id = new_run()
    log = EventLog("run", run_id)
    for text, lang in (("a", "en"), ("b", "en"), ("c", "tr"), ("d", "en")):
        log.publish({"type": "token", "run_id": run_id, "data": {"text": text, "language": lang}})
    log.publish({"type": "log", "run_id": run_id, "message": "x", "data": {}})
    await log.flush()
    rows = [json.loads(r["payload"]) for r in repositories.read_events("run", run_id)]
    assert [(r["seq"], r["type"], r["data"].get("text")) for r in rows] == [
        (1, "token", "ab"), (2, "token", "c"), (3, "token", "d"), (4, "log", None)]


async def test_a_run_from_before_the_event_log_reports_its_state(new_run):
    run_id = new_run()
    repositories.transition_run(run_id, "error", error="It broke.")
    assert [(e["type"], e["data"]) for e in await collect(run_id)] == [
        ("error", {"message": "It broke."})]


async def test_deleting_a_project_leaves_nothing_behind(new_run, gate):
    keep, gone = new_run(), new_run()
    gate.open.set()
    await finish(keep)
    kept = counts(keep)
    gate.open.clear()
    gate.reached.clear()
    runner.start(gone)
    await gate.reached.wait()
    thread = repositories.get_run(gone)["thread_id"]
    conn = database.get_conn()
    assert conn.execute("SELECT 1 FROM checkpoints WHERE thread_id=?", (thread,)).fetchone()
    await runner.delete_project(repositories.get_run(gone)["project_id"])
    assert repositories.get_run(gone) is None
    assert manager.job("run", gone) is None
    for table, col, value in (("checkpoints", "thread_id", thread), ("writes", "thread_id", thread),
                              ("run_events", "run_id", gone), ("sources", "run_id", gone)):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {col}=?", (value,)).fetchone()[0] == 0
    assert counts(keep) == kept


async def test_deleting_a_finished_project_removes_its_vectors(new_run):
    run_id = new_run()
    await finish(run_id)
    vectors = lambda: database.get_conn().execute("SELECT COUNT(*) FROM vec_chunks").fetchone()[0]  # noqa: E731
    assert vectors() > 0
    await runner.delete_project(repositories.get_run(run_id)["project_id"])
    assert vectors() == 0


# --------------------------------------------------------------------------- #
# Approval
# --------------------------------------------------------------------------- #

async def test_only_the_approval_step_asks_for_approval(new_run, gate):
    """Joining or reconnecting in mid-run used to show a false approval request."""
    run_id = new_run()
    runner.start(run_id)
    await gate.reached.wait()
    viewer = asyncio.create_task(collect(run_id))
    await asyncio.sleep(0.05)
    gate.open.set()
    assert "awaiting_approval" not in [e["type"] for e in await viewer]
    assert "awaiting_approval" not in [e["type"] for e in await collect(run_id)]


async def test_approval_round_trip(new_run):
    run_id = new_run(require_approval=True)
    events = await finish(run_id)
    assert events[-1]["type"] == "awaiting_approval"
    assert status(run_id) == project_of(run_id)["status"] == "awaiting_approval"
    tree = events[-1]["data"]["subtopics"]
    assert tree and all(n["children"] == [] for n in tree)
    # A reload shows the request once more.
    assert (await collect(run_id))[-1] == events[-1]

    kept, dropped = tree[0], tree[1]
    await runner.approve(run_id, {"extra_instructions": "short", "approved_subtopics": [
        {"id": kept["id"], "question": "Only this?", "keep": True},
        {"id": dropped["id"], "question": dropped["question"], "keep": False},
        {"id": -1, "question": "And this?", "keep": True},
    ]})
    after = await collect(run_id, events[-1]["seq"])
    assert [(e["type"], e["data"]) for e in after[:2]] == [
        ("status", {"status": "queued"}), ("run_started", {"resumed": True})]
    assert "awaiting_approval" not in [e["type"] for e in after]
    # The approved tree has new ids, which the UI has to learn.
    plan = next(e for e in after if e["type"] == "plan")
    rows = repositories.get_subtopics(project_of(run_id)["id"])
    assert [n["question"] for n in plan["data"]["subtopics"]] == ["Only this?", "And this?"]
    assert {n["id"] for n in plan["data"]["subtopics"]} == {r["id"] for r in rows}
    assert status(run_id) == project_of(run_id)["status"] == "done"
    # The request is over, also for someone who opens the run now.
    assert "awaiting_approval" not in [e["type"] for e in await collect(run_id)]


async def test_an_approval_survives_a_restart_before_it_was_used(new_run, monkeypatch):
    run_id = new_run(require_approval=True)
    await finish(run_id)
    with monkeypatch.context() as m:
        m.setattr(manager, "submit", lambda *a: None)  # the process dies here
        await runner.approve(run_id, {"approved_subtopics": [
            {"id": -1, "question": "Mine?", "keep": True}]})
    await runner.recover()
    assert (status(run_id), repositories.get_run(run_id)["pause_reason"]) == ("paused", "interrupted")
    await runner.resume(run_id)
    assert (await collect(run_id))[-1]["data"] == {"status": "done"}
    assert "Mine?" in [s["question"] for s in repositories.get_subtopics(project_of(run_id)["id"])]


# --------------------------------------------------------------------------- #
# Pausing and going on
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("name", ["planner", "moderator", "researcher", "gap", "synthesizer", "verifier"])
async def test_a_paused_run_continues_without_duplicates(new_run, monkeypatch, name):
    reference = new_run("Same question?", depth="deep")
    await finish(reference)
    expected = counts(reference)

    run_id = new_run("Same question?", depth="deep")
    with monkeypatch.context() as m:
        m.setattr(node[name], "chat_json", failing(LIMIT))
        events = await finish(run_id)
    row = repositories.get_run(run_id)
    assert (row["status"], row["pause_reason"], row["pause_provider"], row["resume_at"]) == (
        "paused", "rate_limit", "claude", "2027-01-01T05:00:00Z")
    assert project_of(run_id)["status"] == "paused"
    assert events[-1]["type"] == "run_paused"
    assert events[-1]["data"] == {
        "reason": "rate_limit", "message": "Limit reached.", "provider": "claude",
        "resume_at": "2027-01-01T05:00:00Z"}

    await runner.resume(run_id)
    after = await collect(run_id, events[-1]["seq"])
    assert status(run_id) == "done"
    row = repositories.get_run(run_id)
    assert (row["pause_reason"], row["pause_message"], row["resume_at"]) == (None, None, None)
    if name != "planner":  # what was finished before the pause is not repeated
        assert not [e for e in after if e["type"] == "node_started" and e["node"] == "planner"]
    assert counts(run_id) == expected
    # The pause is over, also in a replay.
    assert "run_paused" not in [e["type"] for e in await collect(run_id)]


async def test_half_a_report_is_withdrawn_when_the_run_goes_on(new_run, monkeypatch):
    async def _stream(role, messages, **kw):
        yield "Half a "
        raise LIMIT

    run_id = new_run()
    with monkeypatch.context() as m:
        m.setattr(node["synthesizer"], "chat_stream", _stream)
        events = await finish(run_id)
    assert [e["data"]["text"] for e in events if e["type"] == "token"] == ["Half a "]
    await runner.resume(run_id)
    after = await collect(run_id, events[-1]["seq"])
    kinds = [e["type"] for e in after if e["type"] in ("run_started", "report_reset", "token", "report")]
    assert kinds[:2] == ["run_started", "report_reset"] and kinds[-1] == "report"


async def test_an_error_can_be_retried(new_run, monkeypatch):
    run_id = new_run()
    with monkeypatch.context() as m:
        m.setattr(node["synthesizer"], "chat_stream",
                  lambda *a, **kw: (_ for _ in ()).throw(LLMError("server", "Oops.")))
        events = await finish(run_id)
    assert events[-1]["type"] == "error"
    assert status(run_id) == project_of(run_id)["status"] == "error"
    assert repositories.get_run(run_id)["finished_at"]
    await runner.resume(run_id)
    assert repositories.get_run(run_id)["finished_at"] is None
    after = await collect(run_id, events[-1]["seq"])
    assert after[-1]["data"] == {"status": "done"}
    assert repositories.get_run(run_id)["error"] is None


async def test_resuming_with_another_model_affects_only_that_run(new_run, monkeypatch, gate):
    seen: dict[str, set] = {}
    real = node["planner"].chat_json

    async def _chat_json(role, messages, **kw):
        question = messages[-1]["content"].split("ROOT QUESTION:\n")[1].split("\n")[0]
        seen.setdefault(question, set()).add(provider.resolve(role))
        if question == "First?" and len(seen[question]) == 1:
            raise LIMIT
        return await real(role, messages, **kw)

    monkeypatch.setattr(node["planner"], "chat_json", _chat_json)
    # A role override would point at the exhausted model as well.
    repositories.set_setting("model_map", {"planner": "cli/claude/default"})
    gate.open.set()
    first, second = new_run("First?"), new_run("Second?")
    await finish(first)
    assert status(first) == "paused"
    await runner.resume(first, {"kind": "cli", "provider": "codex", "model": None, "effort": None})
    await finish(second)
    await collect(first)
    assert (status(first), status(second)) == ("done", "done")
    assert seen["First?"] == {"cli/claude/default", "cli/codex/default"}
    assert seen["Second?"] == {"cli/claude/default"}
    assert json.loads(repositories.get_run(first)["config"])["active_llm"]["provider"] == "codex"
    assert provider.resolve("planner") == "cli/claude/default"


async def test_costs_add_up_over_a_pause(new_run, monkeypatch):
    real = node["planner"].chat_json

    async def _paid(*a, **kw):
        provider._accumulate("planner", 100, 10, 110, 0.5)
        return await real(*a, **kw)

    monkeypatch.setattr(node["planner"], "chat_json", _paid)
    run_id = new_run()
    with monkeypatch.context() as m:
        m.setattr(node["synthesizer"], "chat_json", failing(LIMIT))
        events = await finish(run_id)
    cost = [e["data"]["cost"] for e in events if e["type"] == "run_cost"]
    assert cost[-1] == {"prompt_tokens": 100, "completion_tokens": 10, "total_tokens": 110,
                        "cost_usd": 0.5, "calls": 1}
    await runner.resume(run_id)
    await collect(run_id)
    row = repositories.get_run(run_id)
    assert (row["tokens_in"], row["llm_calls"], row["cost_usd"]) == (100, 1, 0.5)


# --------------------------------------------------------------------------- #
# Stopping: cancel, shutdown, crash
# --------------------------------------------------------------------------- #

async def test_cancel_a_running_run(new_run, gate):
    run_id = new_run()
    runner.start(run_id)
    viewer = asyncio.create_task(collect(run_id))
    await gate.reached.wait()
    await runner.cancel(run_id)
    assert manager.job("run", run_id) is None
    assert status(run_id) == project_of(run_id)["status"] == "cancelled"
    assert (await viewer)[-1]["data"] == {"status": "cancelled"}


async def test_cancel_a_queued_run(new_run, gate):
    runs = [new_run() for _ in range(3)]
    for r in runs:
        runner.start(r)
    await gate.reached.wait()
    await asyncio.sleep(0.05)
    await runner.cancel(runs[2])
    events = await collect(runs[2])
    assert [e["type"] for e in events] == ["status", "run_finished"]
    gate.open.set()
    for r in runs[:2]:
        assert (await collect(r))[-1]["data"] == {"status": "done"}
    assert status(runs[2]) == "cancelled"


@pytest.mark.parametrize("how", ["awaiting_approval", "paused"])
async def test_cancel_a_run_that_waits(new_run, monkeypatch, how):
    run_id = new_run(require_approval=how == "awaiting_approval")
    with monkeypatch.context() as m:
        if how == "paused":
            m.setattr(node["researcher"], "chat_json", failing(LIMIT))
            m.setattr(node["synthesizer"], "chat_json", failing(LIMIT))
        await finish(run_id)
    assert status(run_id) == how
    await runner.cancel(run_id)
    assert status(run_id) == "cancelled"
    assert (await collect(run_id))[-1]["data"] == {"status": "cancelled"}


async def test_what_is_over_stays_over(new_run, monkeypatch):
    done, cancelled, failed = new_run(), new_run(), new_run()
    await finish(done)
    await runner.cancel(cancelled)
    repositories.transition_run(failed, "error", error="x")
    for run_id, action in (
        (done, runner.cancel), (done, runner.resume), (cancelled, runner.cancel),
        (cancelled, runner.resume), (failed, runner.cancel),
    ):
        before = status(run_id)
        with pytest.raises(RunStateError):
            await action(run_id)
        assert status(run_id) == before
    for run_id in (done, cancelled, failed):
        with pytest.raises(RunStateError):
            await runner.approve(run_id, {"approved_subtopics": []})
    # A step that was still finishing must not revive a cancelled run.
    repositories.set_run_status(cancelled, "done")
    assert status(cancelled) == "cancelled"
    for action in (runner.cancel, runner.resume):
        with pytest.raises(RunNotFoundError):
            await action(999)


async def test_shutdown_pauses_what_is_running(new_run, gate):
    runs = [new_run() for _ in range(3)]
    for r in runs:
        runner.start(r)
    await gate.reached.wait()
    await manager.shutdown()
    for r in runs:
        assert (status(r), repositories.get_run(r)["pause_reason"]) == ("paused", "interrupted")
        assert (await collect(r))[-1]["type"] == "run_paused"
    gate.open.set()
    for r in runs:
        await runner.resume(r)
        assert (await collect(r))[-1]["data"] == {"status": "done"}


async def test_a_crash_is_repaired_at_the_next_start(new_run, gate, monkeypatch):
    waiting = new_run(require_approval=True)
    await finish(waiting)
    done = new_run()
    gate.open.set()
    await finish(done)
    gate.open.clear()
    gate.reached.clear()
    run_id = new_run()
    runner.start(run_id)
    await gate.reached.wait()
    # Kill the task without any of its own handling, and forget the graph.
    job = manager.job("run", run_id)
    with monkeypatch.context() as m:
        async def _nothing(_job):
            return
        m.setattr(job, "driver", runner.DRIVER._replace(stopped=_nothing))
        await manager.shutdown()
    await builder.reset()
    assert status(run_id) == "running"

    await runner.recover()
    assert [status(r) for r in (waiting, done, run_id)] == ["awaiting_approval", "done", "paused"]
    events = await collect(run_id)
    assert events[-1]["type"] == "run_paused"
    assert events[-1]["data"]["reason"] == "interrupted"
    gate.open.set()
    await runner.resume(run_id)
    assert (await collect(run_id))[-1]["data"] == {"status": "done"}
    assert not [e for e in await collect(run_id, events[-1]["seq"])
                if e["type"] == "node_started" and e["node"] == "planner"]


async def test_a_cancelled_checkpoint_does_not_lock_the_database(new_run):
    run_id = new_run()
    await builder.get_compiled_graph()
    await builder._conn.execute("INSERT INTO writes(thread_id, checkpoint_ns, checkpoint_id, task_id, "
                                "idx, channel) VALUES('t', '', 'c', 'x', 0, 'y')")  # and no commit
    await builder.release_checkpointer()
    await asyncio.wait_for(asyncio.to_thread(repositories.set_setting, "k", 1), 5)
    assert database.get_conn().execute("SELECT COUNT(*) FROM writes").fetchone()[0] == 0
    await finish(run_id)
    assert status(run_id) == "done"


async def test_waiting_for_the_checkpointer_does_not_block_reads(new_run):
    """This used to be a deadlock of a minute: the write waited for the checkpointer
    while holding the connection the event loop needed before it could commit."""
    await builder.get_compiled_graph()
    await builder._conn.execute("BEGIN IMMEDIATE")
    write = asyncio.create_task(asyncio.to_thread(repositories.set_setting, "k", 1))
    await asyncio.sleep(0.1)
    before = asyncio.get_running_loop().time()
    assert repositories.get_setting("k") is None  # on the event loop
    repositories.checkpoint_wal()
    assert asyncio.get_running_loop().time() - before < 1
    await builder._conn.commit()
    await write
    assert repositories.get_setting("k") == 1


async def test_only_one_server_repairs_a_data_directory(fresh_env):
    from advanced_web_search.graph.run_manager import RunManager

    one, two = RunManager(), RunManager()
    assert one.lock_data_dir() and one.lock_data_dir()
    assert not two.lock_data_dir()
    await one.shutdown()
    assert two.lock_data_dir()
    await two.shutdown()


# --------------------------------------------------------------------------- #
# Configuration
# --------------------------------------------------------------------------- #

async def test_runs_do_not_share_their_settings(new_run, monkeypatch):
    states = {}
    for name in ("planner",):
        real = getattr(node[name], name)

        async def _spy(state, _real=real):
            states[state["run_id"]] = dict(state)
            return await _real(state)

        monkeypatch.setattr(builder, name, _spy)
    a = new_run(depth="quick", weights={"relevance": 1.0, "authority": 0, "recency": 0,
                                        "citation_impact": 0, "evidence": 0})
    b = new_run(depth="deep", max_subtopics=7, scope={"include_domains": ["example.org"]})
    # Changing the saved settings later does not reach runs that already exist.
    repositories.set_setting("depth", "exhaustive")
    repositories.set_setting("weights", {"relevance": 0.0})
    repositories.set_setting("require_approval", True)
    runner.start(a)
    runner.start(b)
    await asyncio.gather(collect(a), collect(b))
    assert (states[a]["depth"], states[a]["max_subtopics"], states[a]["scope"]) == ("quick", 4, {})
    assert states[a]["weights"]["relevance"] == 1.0
    assert (states[b]["depth"], states[b]["max_subtopics"]) == ("deep", 7)
    assert states[b]["weights"]["relevance"] == 0.4
    assert states[b]["scope"] == {"include_domains": ["example.org"]}
    assert (status(a), status(b)) == ("done", "done")


def test_which_setting_wins(fresh_env):
    repositories.set_setting("depth", "deep")
    repositories.set_setting("max_subtopics", 5)
    assert runner.resolve_config()["max_subtopics"] == 5
    assert runner.resolve_config()["depth"] == "deep"
    # A depth chosen for the run is not watered down by saved single values ...
    assert runner.resolve_config({"depth": "exhaustive"})["max_subtopics"] == 18
    # ... but by the run's own.
    assert runner.resolve_config({"depth": "exhaustive", "max_subtopics": 2})["max_subtopics"] == 2


# --------------------------------------------------------------------------- #
# Repeated writes
# --------------------------------------------------------------------------- #

def test_follow_up_questions_of_an_interrupted_step_are_removed(new_run):
    pid = repositories.get_run(new_run())["project_id"]
    ids = [n["id"] for n in repositories.add_subtopics(pid, [{"question": q} for q in "abc"])]
    repositories.keep_only_subtopics(pid, {999})  # a state that knows none of them
    assert len(repositories.get_subtopics(pid)) == 3
    repositories.keep_only_subtopics(pid, set(ids[:2]))
    assert [s["id"] for s in repositories.get_subtopics(pid)] == ids[:2]


@pytest.mark.parametrize("name", ["planner", "approval", "ranker", "gap_analyzer"])
async def test_a_crash_between_two_steps_loses_neither(new_run, monkeypatch, tmp_path, name):
    """The results of a step are stored before the state that says it is over."""
    run_id = new_run(depth="deep", max_research_rounds=2, gap_min_sources=99)
    saver = type((await builder.get_compiled_graph()).checkpointer)
    real = saver.aput
    crashed = tmp_path / "crashed.db"

    # States are normally saved while the next steps already run. On a slow disk the run
    # could be over before the copy is made, so here every step waits for the state.
    stream = Pregel.astream
    monkeypatch.setattr(Pregel, "astream", lambda *a, **kw: stream(*a, **{**kw, "durability": "sync"}))

    async def _aput(self, config, checkpoint, metadata, new_versions):
        if name in checkpoint["versions_seen"] and not crashed.exists():
            with closing(sqlite3.connect(get_settings().db_path)) as now:
                async with asyncio.timeout(20):
                    while not now.execute(  # the results of the step; not an interrupt
                        "SELECT 1 FROM writes WHERE checkpoint_id=? AND channel NOT LIKE '\\_\\_%' ESCAPE '\\'",
                        (config["configurable"]["checkpoint_id"],),
                    ).fetchone():
                        await asyncio.sleep(0.01)
                with closing(sqlite3.connect(crashed)) as copy:
                    now.backup(copy)
        return await real(self, config, checkpoint, metadata, new_versions)

    monkeypatch.setattr(saver, "aput", _aput)
    await finish(run_id)
    await manager.shutdown()
    await builder.reset()
    with closing(sqlite3.connect(crashed)) as copy:
        with closing(sqlite3.connect(get_settings().db_path)) as now:
            copy.backup(now)
    assert status(run_id) == "running"
    subtopics = {s["id"] for s in repositories.get_subtopics(project_of(run_id)["id"])}

    await runner.recover()
    since = repositories.last_event("run", run_id)["seq"]
    await runner.resume(run_id)
    events = await collect(run_id, since)
    assert status(run_id) == "done"
    assert repositories.get_report(run_id)["markdown"]
    steps = [ev["node"] for ev in events if ev["type"] == "node_started"]
    assert steps[-1] == "finalizer" and steps[0] != name  # it is not done again
    if name != "planner":  # the moderator after it renumbers them
        assert subtopics <= {s["id"] for s in repositories.get_subtopics(project_of(run_id)["id"])}


@pytest.mark.parametrize("action", ["cancel", "delete"])
async def test_stopping_a_run_that_stores_its_last_events(new_run, monkeypatch, action):
    # The run has paused, but its task is still writing that down.
    run_id = new_run(require_approval=True)
    real = repositories.append_events
    storing = threading.Event()

    def _slow(kind, owner_id, frames):
        if frames[-1]["type"] == "awaiting_approval":
            storing.set()
            time.sleep(0.3)
        return real(kind, owner_id, frames)

    monkeypatch.setattr(repositories, "append_events", _slow)
    runner.start(run_id)
    viewer = asyncio.create_task(collect(run_id))
    await asyncio.to_thread(storing.wait)
    if action == "cancel":
        await runner.cancel(run_id)
    else:
        await runner.delete_project(project_of(run_id)["id"])
    assert manager.job("run", run_id) is None
    events = await asyncio.wait_for(viewer, 5)
    if action == "cancel":
        assert events[-1]["data"] == {"status": "cancelled"}
        assert repositories.last_event("run", run_id)["type"] == "run_finished"


async def test_a_step_stopped_before_it_chose_the_next_one_runs_again(new_run, monkeypatch):
    # langgraph stores the result of such a step together with the error that ended it.
    run_id = new_run(depth="deep", max_research_rounds=2, gap_min_sources=99)
    reached, real = asyncio.Event(), node["gap"].chat_json

    async def _wait(*a, **kw):
        reached.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(node["gap"], "chat_json", _wait)
    runner.start(run_id)
    await reached.wait()
    await manager.stop("run", run_id, "shutdown")
    graph = await builder.get_compiled_graph()
    snap = await graph.aget_state(
        {"configurable": {"thread_id": repositories.get_run(run_id)["thread_id"]}})
    assert [t.name for t in snap.tasks if t.error] == ["gap_analyzer"]
    await graph.checkpointer.aput_writes(
        snap.config, [("needs_more_research", False)], snap.tasks[0].id)

    monkeypatch.setattr(node["gap"], "chat_json", real)
    since = repositories.last_event("run", run_id)["seq"]
    await runner.resume(run_id)
    steps = [ev["node"] for ev in await collect(run_id, since) if ev["type"] == "node_started"]
    assert steps[0] == "gap_analyzer" and steps[-1] == "finalizer"
    assert repositories.get_report(run_id)["markdown"]


@pytest.mark.parametrize("reason", ["cancel", "delete", "shutdown"])
async def test_stopping_a_run_before_its_task_took_a_step(new_run, reason):
    run_id = new_run()
    viewer = asyncio.create_task(collect(run_id))
    runner.start(run_id)
    job = manager.job("run", run_id)
    if reason == "cancel":
        repositories.transition_run(run_id, "cancelled", allowed=("created",))
    await manager.stop("run", run_id, reason)
    assert job.task.cancelled() and manager.job("run", run_id) is None
    events = await asyncio.wait_for(viewer, 5)
    if reason == "cancel":
        assert events[-1]["data"] == {"status": "cancelled"}
