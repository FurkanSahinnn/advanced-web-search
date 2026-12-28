"""How research and repo runs end when the model does not cooperate."""

from __future__ import annotations

import asyncio
import importlib
import re

import pytest

from advanced_web_search.db import repositories
from advanced_web_search.graph import runner
from advanced_web_search.graph.run_manager import EventLog
from advanced_web_search.llm.errors import LLMError
from advanced_web_search.utils.aio import gather_or_cancel

node = {
    name: importlib.import_module(f"advanced_web_search.graph.nodes.{name}")
    for name in ("planner", "moderator", "researcher", "gap", "synthesizer", "verifier")
}
SIGNED_OUT = LLMError("auth", "Please sign in again.", provider="claude")
HICCUP = LLMError("timeout", "Too slow.", provider="claude")


@pytest.fixture
def start(fresh_env, reset_graph):
    def _start(*, languages=("en",), depth="quick"):
        repositories.set_setting("require_approval", False)
        repositories.set_setting("depth", depth)
        pid = repositories.create_project("t", "What does X do?", "en", list(languages))
        return repositories.create_run(pid)["id"]
    return _start


async def run(run_id):
    return [ev async for ev in runner.run_stream(run_id)]


def of(events, kind):
    return [e for e in events if e["type"] == kind]


def failing(exc):
    async def _chat(*a, **kw):
        raise exc
    return _chat


def streams(*attempts):
    """chat_stream that plays one attempt per call; an exception ends it."""
    script = list(attempts)

    async def _stream(role, messages, **kw):
        for part in script.pop(0):
            if isinstance(part, BaseException):
                raise part
            yield part
    return _stream


@pytest.mark.parametrize("name, attr", [
    ("planner", "chat_json"), ("moderator", "chat_json"), ("researcher", "chat_json"),
    ("verifier", "chat_json"), ("synthesizer", "chat_json"),
])
async def test_a_blocking_failure_pauses_the_run_with_its_reason(start, monkeypatch, name, attr):
    monkeypatch.setattr(node[name], attr, failing(SIGNED_OUT))
    run_id = start(depth="standard")
    events = await run(run_id)
    row = repositories.get_run(run_id)
    assert (row["status"], row["error"]) == ("paused", None)
    assert (row["pause_reason"], row["pause_message"]) == ("auth", "Please sign in again.")
    assert events[-1]["type"] == "run_paused"
    assert events[-1]["data"] == {
        "reason": "auth", "message": "Please sign in again.", "provider": "claude",
        "resume_at": None,
    }
    assert not of(events, "run_finished") and not of(events, "error")


async def test_blocking_failure_in_the_gap_analysis(start, monkeypatch):
    monkeypatch.setattr(node["gap"], "chat_json", failing(SIGNED_OUT))
    run_id = start(depth="deep")
    await run(run_id)
    assert repositories.get_run(run_id)["status"] == "paused"


async def test_reopening_a_failed_run_repeats_the_error(start, monkeypatch):
    monkeypatch.setattr(node["synthesizer"], "chat_stream", streams([HICCUP]))
    run_id = start()
    events = await run(run_id)
    assert events[-1]["type"] == "error" and "Too slow." in events[-1]["data"]["message"]
    # The same events again; nothing ran (another attempt would add some).
    assert await run(run_id) == events
    assert repositories.get_run(run_id)["status"] == "error"


async def test_other_failures_degrade_but_are_shown(start, monkeypatch):
    for name in ("planner", "moderator", "researcher", "verifier"):
        monkeypatch.setattr(node[name], "chat_json", failing(HICCUP))
    run_id = start(depth="standard")
    events = await run(run_id)
    assert repositories.get_run(run_id)["status"] == "done"
    warnings = of(events, "llm_warning")
    assert len(warnings) == 1  # the same cause is shown once per run
    assert warnings[0]["data"] == {"kind": "timeout", "message": "Too slow.", "provider": "claude"}


@pytest.mark.parametrize("attempts", [([],), (["  \n"],), ([HICCUP],), (["half", HICCUP], ["ha", HICCUP])])
async def test_a_run_without_a_report_is_not_done(start, monkeypatch, attempts):
    monkeypatch.setattr(node["synthesizer"], "chat_stream", streams(*attempts))
    run_id = start()
    events = await run(run_id)
    row = repositories.get_run(run_id)
    assert row["status"] == "error" and row["error"]
    assert repositories.get_report(run_id) is None
    assert events[-1]["type"] == "error"


async def test_a_broken_stream_starts_over(start, monkeypatch):
    monkeypatch.setattr(node["synthesizer"], "chat_stream",
                        streams(["Half a rep", HICCUP], ["Whole ", "report [1]."]))
    run_id = start()
    published = []
    real = EventLog.publish
    monkeypatch.setattr(EventLog, "publish",
                        lambda self, frame: (published.append(frame), real(self, frame)))
    events = await run(run_id)
    assert repositories.get_run(run_id)["status"] == "done"
    assert repositories.get_report(run_id)["markdown"].startswith("Whole report [1].")
    # What the run reported; withdrawn text may be gone before a viewer reads it.
    relevant = [e for e in published if e["type"] in ("token", "report_reset")]
    assert [e["type"] for e in relevant] == ["token", "report_reset", "token", "token"]
    assert relevant[1]["data"] == {"language": "en"}
    assert "over" in of(events, "llm_warning")[0]["message"]


async def test_a_failed_second_language_is_left_out(start, monkeypatch):
    monkeypatch.setattr(node["synthesizer"], "chat", failing(HICCUP))
    run_id = start(languages=("en", "tr"))
    events = await run(run_id)
    assert repositories.get_run(run_id)["status"] == "done"
    assert [r["language"] for r in repositories.get_reports(run_id)] == ["en"]
    assert "Turkish" in of(events, "llm_warning")[0]["message"]


async def test_another_language_stands_in_for_a_failed_primary(start, monkeypatch):
    monkeypatch.setattr(node["synthesizer"], "chat_stream", streams([HICCUP]))
    run_id = start(languages=("en", "tr"))
    await run(run_id)
    assert repositories.get_run(run_id)["status"] == "done"
    assert [r["language"] for r in repositories.get_reports(run_id)] == ["tr"]


async def test_a_finished_report_survives_a_later_blocking_failure(start, monkeypatch):
    # The report is written, then the limit is hit while extracting its claims.
    monkeypatch.setattr(node["synthesizer"], "chat_json", failing(SIGNED_OUT))
    run_id = start()
    await run(run_id)
    assert repositories.get_run(run_id)["status"] == "paused"
    assert "clear pattern [1]" in repositories.get_report(run_id)["markdown"]


async def test_a_failed_rewrite_keeps_the_previous_report(fresh_env, monkeypatch):
    monkeypatch.setattr(node["synthesizer"], "chat_stream", streams([HICCUP]))
    out = await node["synthesizer"].synthesizer({
        "run_id": 1, "root_query": "q", "report_languages": ["en"], "report_markdown": "earlier",
    })
    assert set(out) == {"errors", "llm_calls"} and "Too slow" in out["errors"][0]


async def test_a_rewrite_without_its_main_language_changes_nothing(start, monkeypatch):
    real, reports = node["synthesizer"].chat_stream, []

    async def _stream(role, messages, **kw):
        reports.append(role)
        if len(reports) > 1:
            raise HICCUP
        async for tok in real(role, messages, **kw):
            yield tok

    async def _judge(role, messages, **kw):
        text = "\n".join(m["content"] for m in messages)
        return {"results": [{"id": i, "verdict": "unsupported"}
                            for i in re.findall(r"^(p\d+)\nCLAIM", text, re.M)]}

    monkeypatch.setattr(node["synthesizer"], "chat_stream", _stream)
    monkeypatch.setattr(node["verifier"], "chat_json", _judge)
    run_id = start(languages=("en", "tr"), depth="standard")
    await run(run_id)
    assert len(reports) == 2  # written, and one attempt to rewrite it
    assert [(r["language"], r["ord"]) for r in repositories.get_reports(run_id)] == [("en", 0), ("tr", 1)]
    assert repositories.get_report(run_id)["language"] == "en"
    assert repositories.get_claims(run_id)


async def test_an_unreadable_list_of_claims_is_mentioned(start, monkeypatch):
    async def _chat_json(*a, **kw):
        return None  # not JSON, twice

    monkeypatch.setattr(node["synthesizer"], "chat_json", _chat_json)
    run_id = start()
    events = await run(run_id)
    assert repositories.get_run(run_id)["status"] == "done"
    assert "could not be checked" in of(events, "llm_warning")[0]["message"]


async def test_unexpected_errors_are_stored_without_secrets(start, monkeypatch):
    graph = await runner.get_compiled_graph()

    class _Graph:
        aget_state = graph.aget_state

        def astream(self, *a, **kw):
            async def _gen():
                raise RuntimeError("bad header Bearer abcdef123456789 in request")
                yield  # makes this an async generator
            return _gen()

    async def _get():
        return _Graph()

    monkeypatch.setattr(runner, "get_compiled_graph", _get)
    run_id = start()
    events = await run(run_id)
    for text in (repositories.get_run(run_id)["error"], events[-1]["data"]["message"]):
        assert "bad header" in text and "abcdef123456789" not in text


async def test_gather_or_cancel_stops_the_siblings():
    finished = []

    async def _slow():
        await asyncio.sleep(0.05)
        finished.append(1)

    with pytest.raises(LLMError):
        await gather_or_cancel(_slow(), failing(SIGNED_OUT)(), _slow())
    await asyncio.sleep(0.1)
    assert finished == []

    async def _value(v):
        return v

    assert await gather_or_cancel(_value(1), _value(2)) == [1, 2]
