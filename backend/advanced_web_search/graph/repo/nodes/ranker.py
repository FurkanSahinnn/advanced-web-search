"""
Ranker node — score enriched repos (non-LLM) and keep the top-N.

Mirrors the research ``ranker``: a cross-encoder relevance rerank vs the intent
plus repo-quality heuristics (popularity, momentum, activity, health), combined
into a final score by ``scoring/repo_ranker.py``. Weights are mode-dependent and
user-editable via ``app_settings`` (``repo_score_weights`` / ``repo_trending_weights``).
"""

from __future__ import annotations

import asyncio

from ....db import repositories
from ....scoring import repo_ranker
from ...events import emit, model_load_pending


async def ranker(state: dict) -> dict:
    search_id = state["search_id"]
    mode = state.get("mode", "search")
    repos = list(state.get("enriched") or state.get("candidates") or [])
    top_n = int(state.get("top_n", 8))
    # relevance is scored against the intent (F2) or, for trending, the query text.
    query = (state.get("intent") or state.get("query") or "").strip()
    emit("node_started", search_id, node="ranker", message=f"Ranking {len(repos)} repos")

    errors: list[str] = []
    if not repos:
        emit("node_finished", search_id, node="ranker")
        return {"ranked_repos": []}

    # User-editable weights (namespaced), else the mode default.
    weights_key = "repo_trending_weights" if mode == "trending" else "repo_score_weights"
    try:
        weights = await asyncio.to_thread(repositories.get_setting, weights_key)
    except Exception:
        weights = None

    # Surface a first-use model-load notice so a long download doesn't look frozen.
    notice = model_load_pending("rerank")
    if notice:
        emit("log", search_id, node="ranker", message=notice)

    try:
        scored = await repo_ranker.score_repos(query, repos, weights=weights, mode=mode)
    except Exception as exc:
        errors.append(f"ranker: score_repos failed: {exc}")
        scored = [{**r, "final_score": 0.0, "score": {}, "kept": False} for r in repos]

    scored.sort(key=lambda r: float(r.get("final_score") or 0.0), reverse=True)
    kept = scored[:top_n]

    for i, r in enumerate(kept):
        r["ord"] = i
        emit("repo_scored", search_id, node="ranker",
             full_name=r.get("full_name"), score=r.get("score"),
             final_score=r.get("final_score"), ord=i)

    emit("log", search_id, node="ranker", message=f"Kept top {len(kept)} of {len(scored)}")
    emit("node_finished", search_id, node="ranker")

    out: dict = {"ranked_repos": kept}
    if errors:
        out["errors"] = errors
    return out
