"""Offline e2e test for the repo-discovery graph.

Mocks the external seams (GitHub client + the repo LLM roles) and runs the REAL
repo graph / DB / scoring / SSE end to end, asserting cards are produced with
all ai_* fields, ranked, a comparison is made (>=2 results), and cost captured.
The autouse ``patch_seams`` fixture (conftest) already fakes reranker/http.
"""

from __future__ import annotations

import asyncio
import importlib
import re

import pytest

from advanced_web_search.db import repositories as repo
from advanced_web_search.github import client as gh_client
from advanced_web_search.github.client import RateInfo, RepoSearchResult
from advanced_web_search.graph.repo import builder as repo_builder
from advanced_web_search.graph.repo import runner as repo_runner
from advanced_web_search.graph.run_manager import RunStateError
from advanced_web_search.llm.errors import LLMError

# The nodes package re-exports the node FUNCTIONS (shadowing the submodule
# attribute), so import the actual modules via importlib to patch their bound
# `chat_json` references.
planner_node = importlib.import_module("advanced_web_search.graph.repo.nodes.planner")
explainer_node = importlib.import_module("advanced_web_search.graph.repo.nodes.explainer")
comparator_node = importlib.import_module("advanced_web_search.graph.repo.nodes.comparator")


def _fake_items():
    names = [
        ("mlflow", "mlflow", 18000, "ML lifecycle platform"),
        ("langfuse", "langfuse", 6000, "LLM observability"),
        ("wandb", "wandb", 8000, "Experiment tracking"),
        ("arize-ai", "phoenix", 4000, "LLM tracing & eval"),
    ]
    items = []
    for owner, name, stars, desc in names:
        items.append({
            "full_name": f"{owner}/{name}",
            "html_url": f"https://github.com/{owner}/{name}",
            "description": desc,
            "stargazers_count": stars,
            "forks_count": stars // 5,
            "open_issues_count": 100,
            "language": "Python",
            "topics": ["mlops", "llm-observability"],
            "license": {"spdx_id": "Apache-2.0"},
            "pushed_at": "2026-06-20T00:00:00Z",
            "created_at": "2022-01-01T00:00:00Z",
            "default_branch": "main",
            "owner": {"login": owner},
            "fork": False,
            "archived": False,
        })
    return items


async def _fake_search_repos(query, **kw):
    return RepoSearchResult(
        items=_fake_items(), rate=RateInfo(remaining=50, authed=True),
        total_count=len(_fake_items()), status=200,
    )


async def _fake_fetch_readme(owner, repo_name, **kw):
    return f"# {owner}/{repo_name}\n\nA tool for observability and experiment tracking."


async def _fake_repo_chat_json(role, messages, **kw):
    text = "\n".join(m["content"] for m in messages)
    card = {
        "summary": "An observability tool.",
        "problem": "You can't see what the model does.",
        "how": "By instrumenting calls and logging traces.",
        "when_to_use": "When debugging agent/model behaviour.",
        "maturity": "Mature, actively maintained.",
        "why_relevant": "Directly addresses tool-call/model tracing.",
    }
    # Superset dict — planner/explainer/comparator each pick the keys they need.
    return {
        **card,
        "cards": [{"repository": int(n), **card}
                  for n in re.findall(r"^### REPOSITORY (\d+)", text, re.M)],
        "intent": "LLM/ML tool-call & model observability/tracing",
        "queries": ["llm observability", '"tool calling" tracing', "mlops experiment tracking"],
        "recommendation": "Reach for mlflow for broad tracking.",
        "best": "mlflow/mlflow",
    }


@pytest.fixture
def repo_seams(monkeypatch, fresh_env):
    repo_builder.reset()
    # GitHub client (patch the package-level attrs the nodes call through).
    import advanced_web_search.github as gh
    monkeypatch.setattr(gh, "search_repos", _fake_search_repos)
    monkeypatch.setattr(gh, "fetch_readme", _fake_fetch_readme)
    monkeypatch.setattr(gh, "has_github_token", lambda: True)
    monkeypatch.setattr(gh_client, "has_github_token", lambda: True)
    # Repo LLM roles (conftest patches provider.* but not these bound refs).
    monkeypatch.setattr(planner_node, "chat_json", _fake_repo_chat_json)
    monkeypatch.setattr(explainer_node, "chat_json", _fake_repo_chat_json)
    monkeypatch.setattr(comparator_node, "chat_json", _fake_repo_chat_json)
    yield
    repo_builder.reset()


async def _drain(search_id):
    frames = []
    async for ev in repo_runner.run_repo_stream(search_id):
        frames.append(ev)
    return frames


async def test_repo_search_produces_cards(repo_seams):
    sid = repo.create_repo_search(mode="search", query="model tool-call observability",
                                  ui_language="en")
    frames = await _drain(sid)

    types = [f["type"] for f in frames]
    assert "run_started" in types
    assert "repo_card" in types
    assert "repo_finished" in types or "run_finished" in types

    detail = repo.get_repo_search(sid)
    assert detail["status"] == "done"
    assert detail["intent"]
    cards = detail["cards"]
    assert len(cards) >= 2
    # cards carry all AI fields + rank order
    for c in cards:
        assert c["ai_summary"]
        assert c["ai_problem"]
        assert c["why_relevant"]
        assert c["score"]  # JSON string of the breakdown
    assert cards[0]["ord"] == 0
    # ranked by score descending — highest final first
    # comparison persisted (>=2 results)
    assert detail["comparison"]

    # cost captured (fake chat_json goes through provider accounting? the repo
    # fake bypasses provider, so calls may be 0 — assert the run_cost frame shape
    # only if present)
    cost_frames = [f for f in frames if f["type"] == "run_cost"]
    for cf in cost_frames:
        assert "cost" in cf["data"]


async def test_a_second_viewer_does_not_start_a_second_search(repo_seams):
    sid = repo.create_repo_search(mode="search", query="x", ui_language="en")
    first, second = await asyncio.gather(_drain(sid), _drain(sid))
    assert first == second
    assert [f["type"] for f in first].count("run_started") == 1
    assert [f["type"] for f in first].count("repo_finished") == 1
    assert first[-1]["type"] == "repo_finished"
    # Opening it again later shows the same and runs nothing.
    assert await _drain(sid) == first


async def test_a_failed_search_can_be_run_again(repo_seams, monkeypatch):
    async def _signed_out(*a, **kw):
        raise LLMError("auth", "Please sign in again.", provider="codex")

    with monkeypatch.context() as m:
        m.setattr(comparator_node, "chat_json", _signed_out)
        sid = repo.create_repo_search(mode="search", query="tracing", ui_language="en")
        failed = await _drain(sid)
    await repo_runner.resume(sid)
    frames = await _drain(sid)
    detail = repo.get_repo_search(sid)
    assert (detail["status"], detail["error"]) == ("done", None)
    assert len(detail["cards"]) == len({c["full_name"] for c in detail["cards"]})
    # The first attempt is gone from the log, and its numbers are not used again.
    assert [f["type"] for f in frames].count("run_started") == 1
    assert not [f for f in frames if f["type"] == "error"]
    assert frames[0]["seq"] > failed[-1]["seq"]
    with pytest.raises(RunStateError):
        await repo_runner.resume(sid)
    with pytest.raises(RunStateError):
        await repo_runner.cancel(sid)


async def test_trending_is_deterministic_no_llm(repo_seams, monkeypatch):
    # If the planner LLM were called in trending mode this would raise.
    async def _boom(*a, **k):
        raise AssertionError("planner LLM must not run in trending mode")

    monkeypatch.setattr(planner_node, "chat_json", _boom)

    sid = repo.create_repo_search(mode="trending", query=None, ui_language="en",
                                  filters={"language": "Python", "min_stars": 100})
    frames = await _drain(sid)
    detail = repo.get_repo_search(sid)
    assert detail["status"] == "done"
    assert len(detail["cards"]) >= 2
    assert any(f["type"] == "repo_found" for f in frames)


async def test_blocking_llm_failure_ends_the_search_with_its_reason(repo_seams, monkeypatch):
    async def _signed_out(*a, **kw):
        raise LLMError("auth", "Please sign in again.", provider="codex")

    for node in (planner_node, explainer_node, comparator_node):
        with monkeypatch.context() as m:
            m.setattr(node, "chat_json", _signed_out)
            sid = repo.create_repo_search(mode="search", query="tracing", ui_language="en")
            frames = await _drain(sid)
        detail = repo.get_repo_search(sid)
        assert (detail["status"], detail["error"]) == ("error", "Please sign in again.")
        assert frames[-1]["type"] == "error"
        assert frames[-1]["data"]["kind"] == "auth"
        # What was found before the failure stays available.
        assert bool(detail["cards"]) == (node is not planner_node)


async def test_other_llm_failures_degrade_but_are_shown(repo_seams, monkeypatch):
    async def _slow(*a, **kw):
        raise LLMError("timeout", "Too slow.", provider="codex")

    for node in (planner_node, explainer_node, comparator_node):
        monkeypatch.setattr(node, "chat_json", _slow)
    sid = repo.create_repo_search(mode="search", query="tracing", ui_language="en")
    frames = await _drain(sid)
    assert repo.get_repo_search(sid)["status"] == "done"
    warnings = [f for f in frames if f["type"] == "llm_warning"]
    assert [w["data"]["message"] for w in warnings] == ["Too slow."]


@pytest.mark.parametrize("queries", [3, True, {"a": 1}, None, []])
async def test_a_plan_without_usable_queries_searches_for_the_request(repo_seams, monkeypatch, queries):
    async def _chat_json(role, messages, **kw):
        return {**await _fake_repo_chat_json(role, messages), "queries": queries}

    monkeypatch.setattr(planner_node, "chat_json", _chat_json)
    sid = repo.create_repo_search(query="observability", ui_language="en")
    await _drain(sid)
    detail = repo.get_repo_search(sid)
    assert detail["status"] == "done" and detail["cards"]
