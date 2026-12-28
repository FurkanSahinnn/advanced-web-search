"""
Planner node — turns the head of each mode into a concrete search plan.

  * F2 (mode='search'): LLM (``repo_planner``) reads the NL query and emits an
    intent ("job to be done") + 3-5 keyword query variants. Filters are appended
    as GitHub qualifiers to each variant.
  * F1 (mode='trending'): DETERMINISTIC — build the trending qualifier query set
    from the user's filters; no LLM call.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from ....db import repositories
from ....llm.errors import reraise_blocking
from ....llm.provider import chat_json
from ...events import emit, warn_llm
from ..qualifiers import build_qualifiers, trending_queries


def _coerce_plan(raw: Any) -> dict:
    """Normalize the LLM reply into ``{'intent': str, 'queries': [str,...]}``."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return {}
    if isinstance(raw, list):  # a bare list of queries
        return {"intent": "", "queries": [str(x) for x in raw if x]}
    if not isinstance(raw, dict):
        return {}
    intent = str(raw.get("intent") or raw.get("job") or "").strip()
    queries = raw.get("queries") or raw.get("keywords") or raw.get("variants") or []
    if isinstance(queries, str):
        queries = [queries]
    if not isinstance(queries, list):
        queries = []
    out_q = [str(q).strip() for q in queries if isinstance(q, (str, int)) and str(q).strip()]
    return {"intent": intent, "queries": out_q}


async def planner(state: dict) -> dict:
    search_id = state["search_id"]
    mode = state.get("mode", "search")
    filters = state.get("filters") or {}
    ui_language = state.get("ui_language", "tr")
    variants = int(state.get("query_variants", 3))
    emit("node_started", search_id, node="planner", message="Planning the repo search")

    errors: list[str] = []

    # --- F1: trending is deterministic ---
    if mode == "trending":
        from ....config import get_settings

        s = get_settings()
        queries = trending_queries(
            filters,
            created_within_days=int(state.get("created_within_days", s.repo_created_within_days)),
            min_stars=int(state.get("min_stars", s.repo_min_stars)),
        )
        intent = "New but rapidly-gaining-popularity repositories"
        emit("log", search_id, node="planner", message=f"{len(queries)} trending queries")
        emit("node_finished", search_id, node="planner")
        return {"intent": intent, "queries": queries}

    # --- F2: LLM intent + query variants ---
    query = (state.get("query") or "").strip()
    lang_name = "Turkish" if ui_language == "tr" else "English"
    system = (
        "You are the Planner of a GitHub repository discovery agent. Turn a "
        "natural-language description of what the user is trying to do into a "
        "search plan for the GitHub Search API. Output STRICT JSON only."
    )
    user = (
        f"USER REQUEST:\n{query}\n\n"
        f"Extract the underlying job-to-be-done and produce {max(2, variants)} DISTINCT "
        "GitHub search query variants (keywords, quoted phrases, and topic: tags) that "
        "together maximize recall of the RIGHT repositories. Vary angle/vocabulary; do "
        "NOT add stars:/language:/created: qualifiers (those are added separately).\n\n"
        'Return ONLY this JSON object:\n'
        '  {"intent": "<one-sentence job to be done>", '
        '"queries": ["<variant 1>", "<variant 2>", ...]}\n\n'
        f"Write the intent in {lang_name}. Output the JSON object only, no prose, no fences."
    )
    raw: Any = None
    try:
        raw = await chat_json("repo_planner", [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ])
    except Exception as exc:
        reraise_blocking(exc)
        warn_llm(exc, node="planner")
        errors.append(f"repo_planner: chat_json failed: {exc}")
        raw = None

    plan = _coerce_plan(raw)
    intent = plan.get("intent") or query
    variant_queries = plan.get("queries") or []
    if not variant_queries:
        errors.append("repo_planner: empty plan; falling back to the raw query")
        variant_queries = [query] if query else []
    variant_queries = variant_queries[: max(2, variants)]

    # Append filter qualifiers to every variant.
    quals = build_qualifiers(filters)
    queries = []
    for vq in variant_queries:
        combined = f"{vq} {quals}".strip() if quals else vq.strip()
        if combined and combined not in queries:
            queries.append(combined)
    if not queries and quals:
        queries = [quals]

    try:
        await asyncio.to_thread(repositories.update_repo_search, search_id, intent=intent)
    except Exception as exc:
        errors.append(f"repo_planner: persist intent failed: {exc}")

    emit("plan", search_id, node="planner", message="Plan ready",
         intent=intent, count=len(queries))
    emit("node_finished", search_id, node="planner")

    out: dict = {"intent": intent, "queries": queries}
    if errors:
        out["errors"] = errors
    return out
