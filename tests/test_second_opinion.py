"""A second model judging the claims, during a run and on finished reports."""

from __future__ import annotations

import asyncio
import importlib
import re

import pytest
from fastapi.testclient import TestClient

from advanced_web_search.api.main import create_app
from advanced_web_search.config import CLOUD_DEFAULTS, DEPTH_PRESETS
from advanced_web_search.db import repositories
from advanced_web_search.graph import runner
from advanced_web_search.graph.run_manager import RunStateError, manager
from advanced_web_search.llm import vault
from advanced_web_search.llm.errors import LLMError
from tests.test_run_api import create, frames, wait_for

second = importlib.import_module("advanced_web_search.graph.nodes.second_opinion")
verifier = importlib.import_module("advanced_web_search.graph.nodes.verifier")
REVIEWER = "groq/some-model"


@pytest.fixture
def judge(monkeypatch):
    """Answers for both judges; the verifier supports everything."""
    class Judge:
        verdicts = {}  # claim number -> the reviewer's verdict
        error = None
        gate = None

        def __init__(self):
            self.calls: list[tuple[str, str, dict]] = []

        async def __call__(self, role, messages, **kw):
            text = "\n".join(m["content"] for m in messages)
            self.calls.append((role, text, kw))
            reviewer = role != "verifier"
            if reviewer and self.gate:
                await self.gate.wait()
            if reviewer and self.error:
                raise self.error
            out = []
            for pid, claim in re.findall(r"^(p\d+)\nCLAIM: (.+)$", text, re.M):
                n = 1 if "first" in claim else 2
                verdict = self.verdicts.get(n, "supported") if reviewer else "supported"
                out.append({"id": pid, "verdict": verdict, "quote": "", "reason": f"because {n}"})
            return {"results": out}

        @property
        def reviews(self):
            return [c for c in self.calls if c[0] != "verifier"]

    j = Judge()
    monkeypatch.setattr(verifier, "chat_json", j)
    return j


@pytest.fixture
async def done_run(fresh_env, reset_graph, judge):
    async def _make(**options):
        options = {"require_approval": False, "depth": "quick", "report_languages": ["en"], **options}
        pid = repositories.create_project("t", "What does X do?", "en")
        run_id = repositories.create_run(pid, runner.resolve_config(options))["id"]
        events = [ev async for ev in runner.run_stream(run_id)]
        assert repositories.get_run(run_id)["status"] == "done"
        return run_id, events

    yield _make
    await manager.shutdown()


def summary(run_id):
    stored = runner.load_json(repositories.get_run(run_id)["second_opinion"])
    return {k: v for k, v in stored.items() if k != "calls"}


def of(events, kind):
    return [e["data"] for e in events if e["type"] == kind]


# --------------------------------------------------------------------------- #
# As part of a run
# --------------------------------------------------------------------------- #

async def test_a_run_with_a_second_opinion(done_run, judge):
    judge.verdicts = {2: "unsupported"}
    run_id, events = await done_run(second_opinion={"enabled": True, "model": REVIEWER})
    first, other = repositories.get_claims(run_id)
    assert [(r["model"], r["verdict"], r["rationale"]) for r in first["reviews"] + other["reviews"]] == [
        (REVIEWER, "supported", "because 1"), (REVIEWER, "unsupported", "because 2")]
    # The first verdict stays what it was.
    assert {c["support"] for c in first["citations"] + other["citations"]} == {"supported"}
    assert other["status"] == "supported"
    result = {"model": REVIEWER, "checked": 2, "agreed": 1, "disagreed": 1, "error": None}
    assert summary(run_id) == {**result, "status": "done"}
    assert of(events, "second_opinion_started") == [{"model": REVIEWER, "total": 2}]
    assert of(events, "claim_review") == [
        {"claim_id": c["id"], "model": REVIEWER, "verdict": v, "rationale": r}
        for c, v, r in ((first, "supported", "because 1"), (other, "unsupported", "because 2"))]
    assert of(events, "second_opinion_finished") == [result]
    assert events[-1]["type"] == "run_finished"


async def test_the_reviewer_is_blind_and_exactly_the_chosen_model(done_run, judge):
    repositories.set_setting("model_map", {"verifier": "openai/other"})
    await done_run(second_opinion={"enabled": True, "model": REVIEWER},
                   active_llm={"kind": "cloud", "provider": "openai"})
    (role, prompt, options), = judge.reviews
    assert role == REVIEWER and options["exact"] is True
    own = next(text for r, text, _ in judge.calls if r == "verifier")

    def _items(text):
        return set(re.search(r"<<<BEGIN ITEMS \w+>>>\n(.+)<<<END ITEMS", text, re.S)[1].splitlines())

    assert "SOURCE PASSAGE:" in prompt and _items(prompt) == _items(own)


@pytest.mark.parametrize("off", [None, {"enabled": False, "model": REVIEWER}])
async def test_nothing_happens_unless_asked_for(done_run, judge, off):
    run_id, events = await done_run(second_opinion=off)
    assert not judge.reviews and not of(events, "second_opinion_started")
    assert repositories.get_run(run_id)["second_opinion"] is None


@pytest.mark.parametrize("error, shown", [
    (LLMError("rate_limit", "Limit reached.", provider="groq"), "Limit reached."),
    (LLMError("server", "Broken.", provider="groq"), "Broken."),
    (RuntimeError("boom"), "boom"),
])
async def test_a_failing_reviewer_never_fails_the_run(done_run, judge, error, shown):
    judge.error = error
    run_id, events = await done_run(second_opinion={"enabled": True, "model": REVIEWER})
    stored = summary(run_id)
    assert (stored["status"], stored["checked"]) == ("error", 0) and shown in stored["error"]
    assert of(events, "second_opinion_finished")[0]["error"] == stored["error"]
    assert repositories.get_report(run_id)["markdown"]


async def test_no_usable_model_is_said_plainly(done_run, judge, monkeypatch):
    async def _none(writer):
        return None

    monkeypatch.setattr(second, "choose_model", _none)
    run_id, _ = await done_run(second_opinion={"enabled": True, "model": None})
    assert summary(run_id)["status"] == "error" and "another vendor" in summary(run_id)["error"]


async def test_the_number_of_calls_is_bounded(done_run, judge, monkeypatch):
    run_id, _ = await done_run()
    with_claims = repositories.get_claims(run_id)[0]["citations"][0]["source_id"]
    for i in range(60):
        cid = repositories.insert_claim(run_id, None, f"the first of many, number {i}")
        repositories.insert_citation(cid, with_claims)

    async def _useless(role, messages, **kw):
        judge.calls.append((role, "", kw))
        return {"results": []}

    monkeypatch.setattr(verifier, "chat_json", _useless)
    stored = await second.review(run_id, REVIEWER, depth="quick", publish=lambda f: None)
    assert len(judge.reviews) == second.max_calls("quick") == DEPTH_PRESETS["quick"]["max_citations"] / 10 + 1
    assert stored["status"] == "error" and "no usable answer" in stored["error"]


def test_what_counts_as_a_split():
    split = second.is_split
    assert split("supported", "unsupported") and split("unsupported", "partial")
    assert split("supported", "partial") is False and split("unsupported", "unsupported") is False
    assert split("supported", "unverifiable") is None and split(None, "supported") is None


# --------------------------------------------------------------------------- #
# On a finished report
# --------------------------------------------------------------------------- #

async def test_reviewing_a_finished_report(done_run, judge):
    run_id, before = await done_run()
    judge.gate = asyncio.Event()
    await runner.start_second_opinion(run_id, REVIEWER)
    assert summary(run_id)["status"] == "running"
    assert repositories.get_run(run_id)["status"] == "done"
    with pytest.raises(RunStateError):
        await runner.start_second_opinion(run_id, REVIEWER)
    # Someone who opens the report now follows the review to its end.
    viewer = asyncio.create_task(_collect(run_id))
    await asyncio.sleep(0.1)
    assert not viewer.done()
    judge.gate.set()
    events = await viewer
    kinds = [e["type"] for e in events]
    assert kinds.count("run_finished") == 1 and kinds[-1] == "run_finished"
    assert "run_started" in kinds and of(events, "second_opinion_finished")[0]["checked"] == 2
    assert summary(run_id)["status"] == "done"

    # Another model adds to it, the same one replaces its verdicts.
    await runner.start_second_opinion(run_id, "openai/gpt")
    await _collect(run_id)
    judge.verdicts = {1: "partial"}
    await runner.start_second_opinion(run_id, REVIEWER)
    events = await _collect(run_id)
    assert [e["type"] for e in events].count("second_opinion_started") == 1
    assert [(r["model"], r["verdict"]) for r in repositories.get_claims(run_id)[0]["reviews"]] == [
        ("openai/gpt", "supported"), (REVIEWER, "partial")]


async def test_a_review_asked_for_while_the_run_is_still_ending(done_run, judge, monkeypatch):
    # The run counts as done before its checkpoints are gone and its last event is stored.
    cleaning = asyncio.Event()

    async def _slow(run):
        cleaning.set()
        await asyncio.sleep(0.3)

    monkeypatch.setattr(runner, "_clean_up", _slow)
    judge.gate = asyncio.Event()
    making = asyncio.create_task(done_run())
    await cleaning.wait()
    run_id = repositories.list_library_runs(1, 0)[0]["run_id"]
    await runner.start_second_opinion(run_id, REVIEWER)
    judge.gate.set()
    events = await _collect(run_id)
    kinds = [e["type"] for e in events]
    assert kinds.count("run_finished") == 1 and kinds[-1] == "run_finished"
    assert "second_opinion_finished" in kinds
    await making


async def _collect(run_id):
    import json

    return [json.loads(row["payload"]) async for row in runner.follow(run_id)]


async def test_closing_the_app_ends_the_review_with_a_reason(done_run, judge):
    run_id, _ = await done_run()
    judge.gate = asyncio.Event()
    await runner.start_second_opinion(run_id, REVIEWER)
    await asyncio.sleep(0.1)
    await manager.shutdown()
    assert (summary(run_id)["status"], summary(run_id)["error"]) == ("error", second.STOPPED)
    assert repositories.get_run(run_id)["status"] == "done"


async def test_a_crash_leaves_no_review_running(done_run):
    run_id, _ = await done_run()
    assert repositories.begin_second_opinion(run_id, second.new_summary(REVIEWER))
    assert not repositories.begin_second_opinion(run_id, second.new_summary(REVIEWER))
    await runner.recover()
    assert summary(run_id)["status"] == "error" and repositories.get_run(run_id)["status"] == "done"
    assert repositories.begin_second_opinion(run_id, second.new_summary(REVIEWER))


async def test_only_finished_reports_with_claims(done_run):
    run_id, _ = await done_run()
    repositories.delete_claims(run_id)
    with pytest.raises(RunStateError, match="no cited claims"):
        await runner.start_second_opinion(run_id, REVIEWER)
    pid = repositories.create_project("t", "What does Y do?", "en")
    waiting = repositories.create_run(pid)["id"]
    with pytest.raises(RunStateError):
        await runner.start_second_opinion(waiting, REVIEWER)


def test_the_api_and_the_exports(fresh_env, judge):
    judge.verdicts = {2: "unsupported"}
    with TestClient(create_app()) as client:
        pid, run_id = create(client)
        wait_for(client, run_id, "done")
        url = f"/api/runs/{run_id}/second-opinion"
        assert client.post("/api/runs/999/second-opinion", json={"model": REVIEWER}).status_code == 404
        assert client.post(url, json={"model": "nonsense"}).status_code == 422
        r = client.post(url, json={"model": REVIEWER})
        assert (r.status_code, r.json()) == (202, {"status": "running"})
        assert frames(client, f"/api/runs/{run_id}/stream")[-1][1]["type"] == "run_finished"
        detail = client.get(f"/api/projects/{pid}").json()
        expected = {"model": REVIEWER, "status": "done", "checked": 2, "agreed": 1, "disagreed": 1,
                    "error": None}
        assert detail["report"]["second_opinion"] == expected
        assert client.get(f"/api/runs/{run_id}/report").json()["second_opinion"] == expected
        review = detail["claims"][1]["reviews"][0]
        assert review.pop("created_at") and review == {
            "model": REVIEWER, "verdict": "unsupported", "rationale": "because 2"}
        for fmt in ("markdown", "html"):
            text = client.get(f"/api/runs/{run_id}/export?format={fmt}").text
            assert "Second opinion" in text and "because 2" in text and "because 1" not in text


# --------------------------------------------------------------------------- #
# Choosing a model
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("model, vendor", [
    ("cli/claude/sonnet", "anthropic"), ("cli/codex/default", "openai"),
    ("cli/opencode/anthropic/claude-x", "anthropic"), ("groq/openai/gpt-oss-120b", "openai"),
    ("openrouter/anthropic/claude-haiku-5.5", "anthropic"), ("ollama_chat/qwen3:4b", "alibaba"),
    ("ollama_chat/llama3.2:3b", "meta"), ("gemini/gemini-3", "google"), ("custom/thing", "custom/thing"),
])
def test_vendors(model, vendor):
    assert second.vendor_of(model) == vendor


async def test_the_chosen_model_is_usable_and_of_another_vendor(fresh_env, monkeypatch):
    states = {"claude": "ready", "codex": "ready", "opencode": "ready"}

    async def _clis(**kw):
        return [{"id": c, "state": s, "models": [{"id": "x/mystery"}] if c == "opencode" else [],
                 "presets": {"balanced": {"verifier": f"cli/{c}/default"}}} for c, s in states.items()]

    monkeypatch.setattr(second.agent_cli.status, "get_all", _clis)
    for env in (*vault.CLOUD_ENV.values(), "GOOGLE_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    assert await second.choose_model("cli/claude/opus") == "cli/codex/default"
    assert await second.choose_model("cli/codex/default") == "cli/claude/default"
    states["codex"] = "limit_reached"
    # OpenCode's default model could be anyone's, a named one is not.
    assert await second.choose_model("cli/claude/opus") == "cli/opencode/x/mystery"
    states["opencode"] = "signed_out"
    assert await second.choose_model("cli/claude/opus") is None
    monkeypatch.setenv("OPENAI_API_KEY", "sk-x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-y")
    assert await second.choose_model("cli/claude/opus") == CLOUD_DEFAULTS["openai"]
    assert await second.choose_model("openai/gpt") == CLOUD_DEFAULTS["anthropic"]
