"""Search without a run, the library of earlier runs, and a run's progress."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from advanced_web_search.api.main import create_app
from advanced_web_search.db import repositories
from advanced_web_search.embeddings import loading, reranker
from advanced_web_search.retrieval import library
from advanced_web_search.retrieval.vector_store import _index_sources_sync
from advanced_web_search.sources import integrity
from advanced_web_search.sources.base import SourceCandidate

_LOAD = reranker.load  # conftest.py replaces it


@pytest.fixture
def client(fresh_env):
    with TestClient(create_app()) as c:
        yield c


def stored_run(question="How do solar panels age?", status="done", report=None, sources=()):
    """A run with ``sources`` as (canonical id, title, text)."""
    pid = repositories.create_project("t", question, "en", ["en"])
    run_id = repositories.create_run(pid, config={"depth": "quick"})["id"]
    ids = [repositories.upsert_source(run_id, {
        "canonical_id": cid, "title": title, "abstract": text, "url": f"https://x.example/{cid[-1]}",
    }) for cid, title, text in sources]
    if ids:
        _index_sources_sync(run_id, ids)
    if report:
        repositories.save_report(run_id, report, language="en", ref_ids=ids)
    repositories.set_run_status(run_id, "running")
    if status != "running":
        repositories.set_run_status(run_id, status)
    return run_id


# --------------------------------------------------------------------------- #
# Quick search
# --------------------------------------------------------------------------- #

@pytest.fixture
def hits(monkeypatch):
    def _hit(i, **kw):
        return SourceCandidate(**{
            "title": f"Study {i} of solar panels", "url": f"https://site{i}.example/a", "provider": "crossref",
            "kind": "academic", "doi": f"10.1000/{i}", "abstract": "Solar panels age slowly. " * 60,
            "published_date": "2025-01-01", "venue": "Journal", "cited_by_count": 10, **kw}).normalize()

    found = [_hit(1, cited_by_count=5000), _hit(2), _hit(3), _hit(3), _hit(4, title="About cats", abstract="Cats.")]
    seen = {}

    async def _search(query, **kw):
        seen.update(kw, query=query)
        return found

    async def _look_up(dois):
        return {d: integrity.record("retracted" if d == "10.1000/1" else None, None, True) for d in dois}

    monkeypatch.setattr(library.registry, "search_all", _search)
    monkeypatch.setattr(integrity, "look_up", _look_up)
    return seen


def test_quick_search_scores_and_flags_without_a_model(client, hits, monkeypatch):
    async def _no_llm(*a, **kw):
        raise AssertionError("a quick search must not ask a language model")

    monkeypatch.setattr("advanced_web_search.llm.provider.chat", _no_llm)
    monkeypatch.setattr(reranker, "is_loaded", lambda: False)
    monkeypatch.setattr(reranker, "load", lambda download=True: False if not download else 1 / 0)
    r = client.post("/api/search", json={"query": "solar panels", "limit": 4, "scope": {"since": "2024-01-01"}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["total"], out["ranking"]) == (4, "words")  # the double is merged
    titles = [h["title"][:7] for h in out["results"]]
    assert set(titles[:2]) == {"Study 2", "Study 3"}
    by_title = dict(zip(titles, out["results"]))
    # Most cited, but retracted.
    assert by_title["Study 1"]["integrity"] == {"status": "retracted", "notice_url": None, "checked": True}
    assert by_title["Study 1"]["match_score"] < by_title["Study 2"]["match_score"]
    assert len(by_title["Study 2"]["snippet"]) <= 501
    assert hits["scope"].since == "2024-01-01" and hits["timeout"] < 30
    assert repositories.list_projects() == []  # nothing is stored


@pytest.mark.parametrize("body", [
    {"query": "x"}, {"query": "ok ok", "limit": 0}, {"query": "ok ok", "limit": 1000},
    {"query": "ok ok", "scope": {"include_domains": ["not a domain"]}},
])
def test_quick_search_checks_its_input(client, body):
    assert client.post("/api/search", json=body).status_code == 422


def test_a_load_without_download_leaves_the_door_open(monkeypatch):
    """Otherwise a quick search would keep the next run from fetching the model."""
    monkeypatch.setattr(loading, "hub_reachable", lambda: 1 / 0)
    monkeypatch.setattr(reranker, "_mode", None)
    monkeypatch.setattr(reranker, "_cooldown", loading.Cooldown())
    monkeypatch.setattr(reranker, "load_first", lambda ids, create, download: loading.load_first(
        ids, lambda model_id, local: 1 / 0, download=download))
    assert _LOAD(download=False) is False
    assert reranker._mode is None and not reranker._cooldown.active


# --------------------------------------------------------------------------- #
# Library
# --------------------------------------------------------------------------- #

def test_library_search_covers_sources_and_reports_of_all_runs(client):
    page = ("url:https://a.example/a", "Panel ageing", "Photovoltaic modules lose output every year.")
    first = stored_run("Q one?", sources=[page], report="# Photovoltaic output\n\nThe photovoltaic output drops.")
    second = stored_run("Q two?", sources=[page, ("url:https://b.example/b", "Cats", "Cats sleep a lot.")])
    hits = client.get("/api/library/search", params={"q": "photovoltaic output"}).json()
    assert [(h["run_id"], h["source_id"] is None) for h in hits][0] == (first, True)
    assert hits[0]["text"] == "The photovoltaic output drops." and hits[0]["question"] == "Q one?"
    sources = [h for h in hits if h["source_id"]]
    assert len(sources) == 1 and sources[0]["run_id"] in (first, second)  # the same page only once
    assert "Photovoltaic modules" in sources[0]["text"]
    assert client.get("/api/library/search", params={"q": '"*) OR ('}).json() == []
    assert len(client.get("/api/library/search", params={"q": "photovoltaic cats", "limit": 1}).json()) == 1


def test_library_runs_are_paged(client):
    ids = [stored_run(f"Question {i}?", report="R" if i else None) for i in range(3)]
    rows = client.get("/api/library/runs", params={"limit": 2}).json()
    assert [r["run_id"] for r in rows] == ids[:0:-1] and rows[0]["has_report"]
    (last,) = client.get("/api/library/runs", params={"limit": 2, "offset": 2}).json()
    assert last["question"] == "Question 0?" and not last["has_report"]


def test_progress(client):
    run_id = stored_run(status="running", sources=[("url:a", "A", "Text."), ("url:b", "B", "Text.")])
    first = repositories.get_sources(run_id)[0]["id"]
    repositories.upsert_score(first, {"final_score": 0.5, "kept": True})
    repositories.add_run_query(run_id, None, 2, "q", 3)
    out = client.get(f"/api/runs/{run_id}/progress").json()
    assert (out["status"], out["round"], out["sources_found"], out["sources_kept"]) == ("running", 2, 2, 1)
    assert out["report_languages"] == [] and out["step"] is None
    assert client.get("/api/runs/999/progress").status_code == 404
