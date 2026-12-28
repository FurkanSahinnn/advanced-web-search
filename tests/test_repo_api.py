"""API-surface tests for the repo-discovery router (offline, no graph run).

Uses FastAPI's TestClient against the real app + a fresh temp DB. The graph flow
itself is covered by test_repo_graph; here we exercise routing, DTO mappers,
export, and collections CRUD directly.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from advanced_web_search.api import routes_repo
from advanced_web_search.api.main import create_app
from advanced_web_search.db import repositories as repo
from advanced_web_search.graph.repo import runner as repo_runner
from advanced_web_search.models.schemas import RepoAskRequest


@pytest.fixture
def client(fresh_env, monkeypatch):
    monkeypatch.setattr(repo_runner, "start", lambda search_id: None)
    app = create_app()
    with TestClient(app) as c:
        yield c


def test_create_list_detail_delete(client):
    r = client.post("/api/repo/searches",
                    json={"mode": "search", "query": "llm observability", "ui_language": "en"})
    assert r.status_code == 200, r.text
    sid = r.json()["search"]["id"]
    assert r.json()["search"]["mode"] == "search"
    assert r.json()["search"]["query"] == "llm observability"

    # seed a card directly to exercise the detail + export mappers
    repo.add_repo_cards(sid, [{
        "full_name": "mlflow/mlflow", "url": "https://github.com/mlflow/mlflow",
        "description": "ML lifecycle", "stars": 18000, "language": "Python",
        "topics": ["mlops"], "license": "Apache-2.0",
        "ai_summary": "Tracks experiments", "why_relevant": "matches intent",
        "score": {"relevance": 0.9, "final": 0.8}, "ord": 0,
    }])

    d = client.get(f"/api/repo/searches/{sid}")
    assert d.status_code == 200
    body = d.json()
    assert len(body["cards"]) == 1
    assert body["cards"][0]["full_name"] == "mlflow/mlflow"
    assert body["cards"][0]["topics"] == ["mlops"]
    assert body["cards"][0]["score"]["relevance"] == 0.9

    # listing
    lst = client.get("/api/repo/searches")
    assert lst.status_code == 200
    assert any(s["id"] == sid for s in lst.json())

    # export both formats
    md = client.get(f"/api/repo/searches/{sid}/export?format=markdown")
    assert md.status_code == 200
    assert "mlflow/mlflow" in md.text
    csv_r = client.get(f"/api/repo/searches/{sid}/export?format=csv")
    assert csv_r.status_code == 200
    assert "full_name" in csv_r.text

    # delete
    dele = client.delete(f"/api/repo/searches/{sid}")
    assert dele.status_code == 200
    assert client.get(f"/api/repo/searches/{sid}").status_code == 404


def test_smart_search_requires_query(client):
    r = client.post("/api/repo/searches", json={"mode": "search", "query": "  "})
    assert r.status_code == 422


def test_trending_creates_search(client):
    url = "/api/repo/trending?language=Python&min_stars=100"
    # Reading must not start anything: a prefetch or a reload would cost model calls.
    assert client.get(url).json() == {"search": None}
    assert client.get("/api/repo/searches").json() == []
    r = client.post(url)
    assert r.status_code == 200
    s = r.json()["search"]
    assert s["mode"] == "trending"
    assert s["filters"]["language"] == "Python"
    assert s["filters"]["min_stars"] == 100
    assert client.get(url).json()["search"]["id"] == s["id"]
    assert client.get("/api/repo/trending").json() == {"search": None}
    assert len(client.get("/api/repo/searches").json()) == 1


def test_repo_asks_history_persists(client):
    # add_repo_ask persists; the asks endpoint returns them scoped by repo.
    sid = repo.create_repo_search(mode="search", query="q", ui_language="en")
    repo.add_repo_ask(sid, "mlflow/mlflow", "what is it?", "It tracks runs.", [3], True)
    repo.add_repo_ask(sid, "mlflow/mlflow", "license?", "Apache-2.0", [3], True)
    repo.add_repo_ask(sid, "other/repo", "x?", "y", None, False)

    all_asks = client.get(f"/api/repo/searches/{sid}/asks")
    assert all_asks.status_code == 200
    assert len(all_asks.json()) == 3

    scoped = client.get(f"/api/repo/searches/{sid}/asks?full_name=mlflow/mlflow")
    assert scoped.status_code == 200
    body = scoped.json()
    assert len(body) == 2
    assert body[0]["question"] == "what is it?"
    assert body[0]["references"] == [3]
    assert body[0]["grounded"] is True


def test_collection_export(client):
    cid = repo.create_collection("Tools")
    repo.add_collection_item(cid, "mlflow/mlflow",
                             url="https://github.com/mlflow/mlflow", note="core")
    md = client.get(f"/api/repo/collections/{cid}/export?format=markdown")
    assert md.status_code == 200
    assert "# Tools" in md.text
    assert "mlflow/mlflow" in md.text
    csv_r = client.get(f"/api/repo/collections/{cid}/export?format=csv")
    assert csv_r.status_code == 200
    assert "full_name" in csv_r.text and "mlflow/mlflow" in csv_r.text


def test_collections_crud(client):
    r = client.post("/api/repo/collections", json={"name": "Observability"})
    assert r.status_code == 200
    cid = r.json()["collection"]["id"]

    add = client.post(f"/api/repo/collections/{cid}/items",
                      json={"full_name": "mlflow/mlflow",
                            "url": "https://github.com/mlflow/mlflow", "note": "core"})
    assert add.status_code == 200
    assert add.json()["collection"]["item_count"] == 1

    got = client.get(f"/api/repo/collections/{cid}")
    assert got.status_code == 200
    assert len(got.json()["items"]) == 1
    item_id = got.json()["items"][0]["id"]

    lst = client.get("/api/repo/collections")
    assert lst.status_code == 200
    assert lst.json()[0]["item_count"] == 1

    rm = client.delete(f"/api/repo/collections/{cid}/items/{item_id}")
    assert rm.status_code == 200
    assert client.get(f"/api/repo/collections/{cid}").json()["items"] == []

    client.delete(f"/api/repo/collections/{cid}")
    assert client.get(f"/api/repo/collections/{cid}").status_code == 404


@pytest.fixture
def asked(client, monkeypatch):
    """A search with two repos; answers cite the excerpt they are given."""
    async def _chat(role, messages, **kw):
        return "It says so [1]."

    monkeypatch.setattr(routes_repo, "chat", _chat)
    sid = repo.create_repo_search(query="tools", ui_language="en")
    repo.add_repo_cards(sid, [
        {"full_name": f"o/{name}", "url": f"https://github.com/o/{name}", "ord": i,
         "readme_excerpt": f"The {name} tool measures the weather with great care every day."}
        for i, name in enumerate(("alpha", "beta"))
    ])

    async def _ask(name):
        body = RepoAskRequest(question="What does the tool measure?", full_name=f"o/{name}")
        return await routes_repo.ask_repo(sid, body)

    return _ask


async def test_two_first_questions_share_one_run(asked):
    await asyncio.gather(asked("alpha"), asked("beta"))
    assert len(repo.list_projects()) == 1
    assert [(await asked(name)).grounded for name in ("alpha", "beta")] == [True, True]


async def test_questions_work_after_their_project_was_deleted(asked):
    assert (await asked("alpha")).grounded
    repo.delete_project(repo.list_projects()[0]["id"])
    assert [(await asked(name)).grounded for name in ("alpha", "beta")] == [True, True]
