"""Usage estimates and the version check."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from advanced_web_search import __version__, version_check
from advanced_web_search.api.main import create_app
from advanced_web_search.config import DEPTH_PRESETS
from advanced_web_search.db import repositories
from advanced_web_search.graph.nodes.second_opinion import max_calls
from advanced_web_search.graph.runner import resolve_config
from tests.test_research_pipeline import run, start, use_model, world  # noqa: F401  (fixture)


@pytest.fixture
def client(fresh_env, monkeypatch):
    use_model(monkeypatch, "openai/some-model")
    with TestClient(create_app()) as c:
        yield c


def ask(client, depth="quick", **params):
    r = client.get("/api/estimate", params={"depth": depth, **params})
    assert r.status_code == 200, r.text
    return r.json()


def finished(calls, tokens=1000, depth="quick", languages=("en",), opinion=None, status="done"):
    pid = repositories.create_project("t", "q", "en", list(languages))
    config = resolve_config({"depth": depth, "report_languages": list(languages)})
    run_id = repositories.create_run(pid, config=config)["id"]
    repositories.add_run_cost(run_id, {"calls": calls, "prompt_tokens": tokens})
    if opinion:
        repositories.set_second_opinion(run_id, {"calls": opinion})
    repositories.set_run_status(run_id, "running")
    repositories.set_run_status(run_id, status)
    return run_id


# --------------------------------------------------------------------------- #
# Estimate
# --------------------------------------------------------------------------- #

def test_presets_are_the_basis_at_first(client):
    assert ask(client) == {"calls_min": 6, "calls_max": 8, "tokens_min": None, "tokens_max": None,
                           "basis": "preset", "runs_considered": 0}
    for depth, preset in DEPTH_PRESETS.items():
        one, three = ask(client, depth), ask(client, depth, languages=3)
        assert one["calls_min"] <= one["calls_max"] <= preset["max_llm_calls"]
        assert three["calls_max"] > one["calls_max"]
        assert ask(client, depth, second_opinion=True)["calls_max"] == one["calls_max"] + max_calls(depth)


@pytest.mark.parametrize("depth", list(DEPTH_PRESETS))
@pytest.mark.parametrize("languages", [("en",), ("en", "tr", "de")])
@pytest.mark.parametrize("smooth", [True, False])
async def test_real_runs_stay_within_the_preset_estimate(world, depth, languages, smooth):  # noqa: F811
    from advanced_web_search.graph.estimate import estimate

    if smooth:
        world.unsupported, world.issues = set(), []
    expected = estimate(depth, len(languages), False)
    await run(start(depth, languages, gap_min_sources=1 if smooth else 999))
    assert expected.calls_min <= len(world.calls) <= expected.calls_max


def test_a_small_local_model_may_need_more_calls(client, monkeypatch):
    use_model(monkeypatch, "ollama_chat/qwen3:4b")
    assert ask(client, "deep")["calls_max"] == DEPTH_PRESETS["deep"]["max_llm_calls"]


def test_own_runs_are_the_better_basis(client):
    finished(9, 900)
    finished(30, status="error")
    finished(40, depth="deep")
    finished(50, languages=("en", "tr"))
    finished(11, 1100)
    assert ask(client)["basis"] == "preset"  # two runs say too little
    finished(14, 1400, opinion=4)  # its second opinion does not count
    assert ask(client) == {"calls_min": 9, "calls_max": 11, "tokens_min": 900, "tokens_max": 1100,
                           "basis": "history", "runs_considered": 3}
    more = ask(client, second_opinion=True)
    assert more["calls_min"] == 10 and more["tokens_min"] == 1000


def test_what_is_left_of_a_run(client):
    pid = repositories.create_project("t", "q", "en", ["en"])
    run_id = repositories.create_run(pid)["id"]
    repositories.add_run_cost(run_id, {"calls": 1})
    left = ask(client, run_id=run_id)
    assert (left["calls_min"], left["calls_max"]) == (5, 7)
    repositories.add_run_cost(run_id, {"calls": 100})
    assert ask(client, run_id=run_id)["calls_min"] == 0


def test_bad_questions(client):
    for query in ("", "?depth=huge", "?depth=quick&languages=0", "?depth=quick&languages=99"):
        assert client.get(f"/api/estimate{query}").status_code == 422


# --------------------------------------------------------------------------- #
# Version
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize("latest, current, newer", [
    ("v1.2.0", "1.1.9", True), ("1.10", "1.9.5", True), ("v1.2", "1.2.0", False), ("1.0", "1.1", False),
    ("1.2.0", "1.2.0rc1", True), ("1.2.0", "1.2.0.dev3", True), ("1.2.0", "1.2.0+local", False),
    ("nightly", "1.0", False), ("1.0", "0.0.0+unknown", True),
])
def test_comparing_versions(latest, current, newer):
    assert version_check.is_newer(latest, current) is newer


@pytest.fixture
def github(monkeypatch):
    """Answers with ``.reply`` and records the requests."""
    class GitHub:
        reply = httpx.Response(200, json={
            "tag_name": "v99.1.0", "html_url": "https://github.com/x/y/releases/tag/v99.1.0"})
        requests: list[httpx.Request] = []

        def __call__(self, request):
            self.requests.append(request)
            if isinstance(self.reply, Exception):
                raise self.reply
            return self.reply

    hub, real = GitHub(), httpx.AsyncClient
    hub.requests = []
    monkeypatch.setattr(version_check.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(hub), **kw))
    return hub


def test_the_check_runs_only_on_request_and_says_nothing_about_the_user(client, github, monkeypatch):
    monkeypatch.setenv("AWSEARCH_CONTACT_EMAIL", "someone@example.org")
    assert client.get("/api/version").json() == {"current": __version__}
    assert client.get("/api/version/check").status_code in (404, 405)
    assert not github.requests
    assert client.post("/api/version/check").json() == {
        "current": __version__, "latest": "99.1.0", "update_available": True,
        "url": "https://github.com/x/y/releases/tag/v99.1.0", "error": None}
    (request,) = github.requests
    assert request.headers["user-agent"] == "advanced-web-search"
    assert set(request.headers) <= {"host", "accept", "accept-encoding", "connection", "user-agent"}
    assert not request.url.query and not request.content


@pytest.mark.parametrize("reply, error", [
    (httpx.Response(404), "No release"), (httpx.Response(403), "refusing"), (httpx.Response(500), "500"),
    (httpx.ConnectTimeout("secret detail"), "could not be reached"),
    (httpx.Response(200, text="<html>"), "could not be read"), (httpx.Response(200, json=[]), "could not be read"),
])
def test_a_failed_check_says_why(client, github, reply, error):
    github.reply = reply
    out = client.post("/api/version/check").json()
    assert error in out["error"] and "secret" not in out["error"]
    assert out["latest"] is None and out["update_available"] is False


def test_only_links_to_github_are_shown(client, github):
    github.reply = httpx.Response(200, content=json.dumps(
        {"tag_name": "v99", "html_url": "javascript:alert(1)"}))
    assert client.post("/api/version/check").json()["url"] is None
