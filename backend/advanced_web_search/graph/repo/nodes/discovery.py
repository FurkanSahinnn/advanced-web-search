"""
Discovery node — fan the plan's queries out over the GitHub Search API.

Merges/dedups candidates by ``owner/repo``, drops forks/archived/mirrors/
disabled, normalizes each payload, and caps to ``max_candidates``. Rate-limit
aware: once GitHub's budget is spent it stops fanning out, emits a
``rate_limit`` notice, and returns whatever it gathered (never raises).
"""

from __future__ import annotations

from typing import Any

from .... import github
from ...events import emit


async def discovery(state: dict) -> dict:
    search_id = state["search_id"]
    queries = state.get("queries") or []
    max_candidates = int(state.get("max_candidates", 30))
    # per-query page size: enough to fill the budget across a few variants
    per_page = max(10, min(50, max_candidates))
    emit("node_started", search_id, node="discovery",
         message=f"Searching GitHub ({len(queries)} queries)")

    errors: list[str] = []
    by_name: dict[str, dict] = {}
    rate_limited = False

    for q in queries:
        if len(by_name) >= max_candidates:
            break
        try:
            result = await github.search_repos(q, per_page=per_page)
        except Exception as exc:
            errors.append(f"discovery: search failed for {q!r}: {exc}")
            continue

        for item in result.items:
            if github.is_low_quality_repo(item):
                continue
            norm = github.normalize_repo(item)
            name = norm.get("full_name")
            if not name or name in by_name:
                continue
            # keep the richest payload's raw for later enrich fallback
            norm["raw"] = item
            by_name[name] = norm
            emit("repo_found", search_id, node="discovery",
                 repo={k: norm[k] for k in ("full_name", "url", "description",
                                            "stars", "language", "topics") if k in norm})
            if len(by_name) >= max_candidates:
                break

        # Stop fanning out if the GitHub budget is spent.
        if result.rate.exhausted:
            rate_limited = True
            emit("rate_limit", search_id, node="discovery",
                 message="GitHub rate limit reached — showing partial results. "
                         "Add a GITHUB_TOKEN in Settings to raise the limit.",
                 remaining=result.rate.remaining, reset=result.rate.reset,
                 authed=result.rate.authed)
            break

    candidates: list[dict[str, Any]] = list(by_name.values())
    emit("log", search_id, node="discovery", message=f"{len(candidates)} candidate repos")
    emit("node_finished", search_id, node="discovery")

    out: dict = {"candidates": candidates, "rate_limited": rate_limited}
    if errors:
        out["errors"] = errors
    return out
