"""Round-trip tests for the repo-discovery persistence layer.

Uses the ``fresh_env`` fixture (a fresh temp DB) to exercise the new tables +
repository functions: create search -> add cards -> read back -> cascade delete,
plus snapshots and collections CRUD.
"""

from __future__ import annotations

from advanced_web_search.db import repositories as repo


def test_repo_search_and_cards_round_trip(fresh_env):
    sid = repo.create_repo_search(
        mode="search", query="llm observability", ui_language="tr",
        filters={"language": "Python", "min_stars": 100},
    )
    assert isinstance(sid, int) and sid > 0

    repo.update_repo_search(sid, intent="LLM/ML tool-call & model observability")
    ids = repo.add_repo_cards(sid, [
        {
            "full_name": "mlflow/mlflow", "url": "https://github.com/mlflow/mlflow",
            "description": "ML lifecycle", "stars": 18000, "forks": 4000,
            "open_issues": 1200, "language": "Python",
            "topics": ["mlops", "tracking"], "license": "Apache-2.0",
            "momentum": 12.5, "ai_summary": "Tracks experiments",
            "ai_problem": "reproducibility", "ai_how": "logging api",
            "ai_when": "when tracking runs", "ai_maturity": "mature",
            "why_relevant": "matches observability intent",
            "score": {"relevance": 0.9, "final": 0.82}, "raw": {"id": 1}, "ord": 0,
        },
        {
            "full_name": "langfuse/langfuse", "url": "https://github.com/langfuse/langfuse",
            "stars": 6000, "topics": ["llm-observability"], "ord": 1,
        },
    ])
    assert len(ids) == 2

    detail = repo.get_repo_search(sid)
    assert detail is not None
    assert detail["intent"] == "LLM/ML tool-call & model observability"
    assert detail["mode"] == "search"
    assert len(detail["cards"]) == 2
    # ordered by ord
    assert detail["cards"][0]["full_name"] == "mlflow/mlflow"
    assert detail["cards"][0]["stars"] == 18000
    assert detail["cards"][1]["full_name"] == "langfuse/langfuse"

    # status + cost accumulation
    repo.set_repo_search_status(sid, "done")
    repo.add_repo_search_cost(sid, {"prompt_tokens": 100, "completion_tokens": 50,
                                    "cost_usd": 0.01, "calls": 3})
    repo.add_repo_search_cost(sid, {"prompt_tokens": 10, "completion_tokens": 5,
                                    "cost_usd": 0.001, "calls": 1})
    row = repo.get_repo_search(sid, with_cards=False)
    assert row["status"] == "done"
    assert row["tokens_in"] == 110
    assert row["llm_calls"] == 4

    # listing sees it
    assert any(s["id"] == sid for s in repo.list_repo_searches())

    # cascade delete removes cards too
    repo.delete_repo_search(sid)
    assert repo.get_repo_search(sid) is None
    # cards gone (a fresh search would start at empty)
    assert repo.get_repo_search(sid, with_cards=False) is None


def test_delete_search_cleans_up_ask_artifacts(fresh_env):
    # ask-this-repo lazily creates a project + run + a repo_ask_indexed setting.
    # Deleting the search must clean them up (no orphan project/run/setting).
    sid = repo.create_repo_search(mode="search", query="q", ui_language="en")
    pid = repo.create_project("Repo Q&A: q", "owner/repo", "auto")
    run = repo.create_run(pid)
    repo.update_repo_search(sid, run_id=run["id"])
    repo.set_setting(f"repo_ask_indexed:{sid}", ["owner/repo"])

    assert repo.get_project(pid) is not None
    repo.delete_repo_search(sid)

    assert repo.get_repo_search(sid) is None
    assert repo.get_project(pid) is None            # project cascade-deleted
    assert repo.get_run(run["id"]) is None          # run cascaded with the project
    assert repo.get_setting(f"repo_ask_indexed:{sid}") is None


def test_star_snapshots(fresh_env):
    repo.add_star_snapshot("mlflow/mlflow", 100, 10)
    repo.add_star_snapshot("mlflow/mlflow", 180, 12)
    latest = repo.latest_snapshot("mlflow/mlflow")
    assert latest is not None
    assert latest["stars"] == 180
    # window query returns both (cutoff far in the past)
    rows = repo.snapshots_since("mlflow/mlflow", "2000-01-01T00:00:00")
    assert len(rows) == 2
    assert rows[0]["stars"] == 100  # oldest first
    # no snapshots for an unknown repo
    assert repo.latest_snapshot("nobody/nothing") is None


def test_collections_crud(fresh_env):
    cid = repo.create_collection("Observability tools")
    assert isinstance(cid, int)
    repo.add_collection_item(cid, "mlflow/mlflow", url="https://github.com/mlflow/mlflow",
                             note="core")
    repo.add_collection_item(cid, "langfuse/langfuse")

    cols = repo.list_collections()
    assert len(cols) == 1
    assert cols[0]["item_count"] == 2

    detail = repo.get_collection(cid)
    assert detail is not None
    assert len(detail["items"]) == 2
    first_item_id = detail["items"][0]["id"]

    repo.rename_collection(cid, "ML Observability")
    assert repo.get_collection(cid)["name"] == "ML Observability"

    repo.delete_collection_item(first_item_id)
    assert len(repo.get_collection(cid)["items"]) == 1

    repo.delete_collection(cid)  # items cascade
    assert repo.get_collection(cid) is None
