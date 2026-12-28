"""The HTTP side of runs: options, status codes and the event stream."""

from __future__ import annotations

import importlib
import json
import time

import pytest
from fastapi.testclient import TestClient

from advanced_web_search.api.main import create_app
from advanced_web_search.db import repositories
from advanced_web_search.graph.repo import runner as repo_runner
from advanced_web_search.llm.errors import LLMError

planner = importlib.import_module("advanced_web_search.graph.nodes.planner")


@pytest.fixture
def client(fresh_env):
    with TestClient(create_app()) as c:
        yield c


def create(client, **options):
    body = {"query": "What does X do?", "language": "en", "depth": "quick",
            "require_approval": False, **options}
    r = client.post("/api/projects", json=body)
    assert r.status_code == 200, r.text
    return r.json()["project"]["id"], r.json()["run"]["id"]


def frames(client, url, **kw):
    """The SSE stream as (id, event) pairs; ends when the server closes it."""
    out, seq = [], None
    with client.stream("GET", url, **kw) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("id: "):
                seq = int(line[4:])
            elif line.startswith("data: "):
                out.append((seq, json.loads(line[6:])))
                seq = None
    return out


def wait_for(client, run_id, status):
    for _ in range(200):
        run = client.get(f"/api/runs/{run_id}").json()
        if run["status"] == status:
            return run
        time.sleep(0.05)
    raise AssertionError(f"run is {run['status']}, not {status}")


def test_a_run_needs_no_viewer(client):
    pid, run_id = create(client)
    wait_for(client, run_id, "done")
    detail = client.get(f"/api/projects/{pid}").json()
    assert detail["project"]["status"] == "done"


def test_stream_resumes_from_the_last_event(client):
    _, run_id = create(client)
    url = f"/api/runs/{run_id}/stream"
    everything = frames(client, url)
    assert everything[-1][1]["type"] == "run_finished"
    stored = frames(client, url)
    assert all(i == ev["seq"] for i, ev in stored)
    middle = stored[len(stored) // 2][0]
    rest = [f for f in stored if f[0] > middle]
    assert frames(client, f"{url}?after={middle}") == rest
    assert frames(client, url, headers={"Last-Event-ID": str(middle)}) == rest
    # A browser that reconnects by itself repeats the old URL: the header is newer.
    assert frames(client, f"{url}?after=1", headers={"Last-Event-ID": str(middle)}) == rest
    assert frames(client, url, headers={"Last-Event-ID": "x"}) == stored
    # Opening a finished run again does not run it again.
    assert frames(client, url) == stored


def test_status_codes(client):
    _, run_id = create(client)
    wait_for(client, run_id, "done")
    for action, body in (("approve", {"approved_subtopics": []}), ("cancel", None), ("resume", None)):
        r = client.post(f"/api/runs/{run_id}/{action}", json=body)
        assert (r.status_code, client.get(f"/api/runs/{run_id}").json()["status"]) == (409, "done")
        assert "done" in r.json()["detail"]
        assert client.post(f"/api/runs/999/{action}", json=body).status_code == 404
    assert client.get("/api/runs/999/stream").status_code == 404
    assert client.get("/api/repo/searches/999/stream").status_code == 404
    assert client.post("/api/repo/searches/999/resume").status_code == 404


def test_pause_and_resume(client, monkeypatch):
    async def _limit(*a, **kw):
        raise LLMError("rate_limit", "Limit reached.", provider="claude", resets_at="2027-01-01T05:00:00Z")

    with monkeypatch.context() as m:
        m.setattr(planner, "chat_json", _limit)
        pid, run_id = create(client)
        run = wait_for(client, run_id, "paused")
    assert (run["pause_reason"], run["pause_provider"], run["resume_at"]) == (
        "rate_limit", "claude", "2027-01-01T05:00:00Z")
    assert client.get(f"/api/projects/{pid}").json()["project"]["status"] == "paused"
    r = client.post(f"/api/runs/{run_id}/resume", json={
        "active_llm": {"kind": "cli", "provider": "codex", "model": None, "effort": None}})
    assert r.status_code == 200, r.text
    run = wait_for(client, run_id, "done")
    assert run["config"]["active_llm"]["provider"] == "codex"
    assert run["pause_reason"] is None


def test_options_belong_to_the_run(client):
    weights = {"relevance": 1, "authority": 0, "recency": 0, "citation_impact": 0, "evidence": 0}
    _, run_id = create(
        client, depth="deep", weights=weights, max_subtopics=3, report_languages=["en", "tr"],
        scope={"include_domains": ["https://www.Example.com/x", "example.com"], "since": "2024-01-01",
               "kinds": ["academic"]},
        second_opinion={"enabled": True, "model": "cli/codex/gpt-5#low"},
    )
    config = client.get(f"/api/runs/{run_id}").json()["config"]
    assert (config["depth"], config["max_subtopics"], config["require_approval"]) == ("deep", 3, False)
    assert config["weights"]["relevance"] == 1
    assert config["report_languages"] == ["en", "tr"]
    assert config["scope"] == {"include_domains": ["example.com"], "exclude_domains": [],
                               "since": "2024-01-01", "until": None, "kinds": ["academic"]}
    assert config["second_opinion"] == {"enabled": True, "model": "cli/codex/gpt-5#low"}
    for key in ("depth", "weights", "require_approval", "max_subtopics"):
        assert repositories.get_setting(key) is None


def test_a_saved_setting_survives_a_new_project(client):
    repositories.set_setting("max_subtopics", 5)
    create(client, depth="quick")
    assert repositories.get_setting("max_subtopics") == 5


@pytest.mark.parametrize("bad", [
    {"depth": "bottomless"},
    {"max_subtopics": 0},
    {"weights": {"relevance": -1}},
    {"weights": dict.fromkeys(("relevance", "authority", "recency", "citation_impact", "evidence"), 0)},
    {"scope": {"include_domains": ["not a domain"]}},
    {"scope": {"since": "2025-01-01", "until": "2024-01-01"}},
    {"scope": {"include_domains": ["a.com"], "exclude_domains": ["a.com"]}},
    {"scope": {"kinds": ["gossip"]}},
    {"second_opinion": {"enabled": True, "model": "cli/nobody/x"}},
    {"second_opinion": {"enabled": True, "model": "gpt-5"}},
    {"second_opinion": {"kind": "cli", "provider": "codex"}},
])
def test_invalid_options_are_refused(client, bad):
    r = client.post("/api/projects", json={"query": "What does X do?", **bad})
    assert r.status_code == 422
    assert client.get("/api/projects").json() == []


def test_deleting_a_project(client):
    pid, run_id = create(client)
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/runs/{run_id}").status_code == 404
    assert client.get(f"/api/runs/{run_id}/stream").status_code == 404


def test_a_repo_search_depth_belongs_to_the_search(client, monkeypatch):
    monkeypatch.setattr(repo_runner, "start", lambda search_id: None)
    r = client.post("/api/repo/searches", json={"mode": "search", "query": "x", "depth": "deep"})
    row = repositories.get_repo_search(r.json()["search"]["id"], False)
    assert json.loads(row["config"]) == {"depth": "deep"}
    assert repositories.get_setting("repo_depth") is None
