"""
Shared state contract for the repo-discovery graph.

A ``TypedDict(total=False)`` over which the linear repo flow runs. Only two
fields carry accumulating reducers (``candidates`` merges discovery output like
``ResearchState.candidates``; ``errors`` accumulates); everything else is
last-write-wins. There is NO fan-out today, but ``candidates`` keeps the
``operator.add`` reducer for parity + future multi-query fan-out.

Every node:
  * reads what it needs and returns ONLY the keys it changes,
  * emits frames via ``graph/events.py`` ``emit(...)`` (search_id in the run_id slot),
  * persists durable artifacts through ``db.repositories`` (SQLite is the truth),
  * never raises except for a blocking ``LLMError``, which ends the run (other
    failures append to ``errors`` and degrade).
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


def _add(a: list | None, b: list | None) -> list:
    return (a or []) + (b or [])


class RepoSearchState(TypedDict, total=False):
    # --- identity / config (seeded at run start, read-only thereafter) ---
    search_id: int
    mode: str                 # 'search' | 'trending'
    ui_language: str          # 'tr' | 'en'
    query: str                # NL query (F2); '' for trending (F1)
    filters: dict[str, Any]   # language, min_stars, license, pushed_after, hide_forks, topics...
    authed: bool              # a GitHub token is available (raises the K caps)

    # breadth knobs (from REPO_PRESETS + persisted overrides + keyless clamps)
    max_candidates: int
    top_n: int
    enrich_top_k: int
    query_variants: int
    comparison_enabled: bool

    # --- planning ---
    intent: str               # planner-extracted job-to-be-done
    queries: list[str]        # concrete GitHub search query strings

    # --- discovery (fan-out merge field; seed to [] in initial_state) ---
    candidates: Annotated[list[dict[str, Any]], operator.add]
    rate_limited: bool        # discovery hit the GitHub rate-limit budget

    # --- enrich / rank / explain (last-write-wins) ---
    enriched: list[dict[str, Any]]
    ranked_repos: list[dict[str, Any]]
    cards: list[dict[str, Any]]
    comparison: dict[str, Any]

    # --- bookkeeping ---
    errors: Annotated[list[str], _add]


def initial_state(
    *,
    search_id: int,
    mode: str,
    ui_language: str,
    query: str,
    filters: dict[str, Any] | None = None,
    authed: bool = False,
    max_candidates: int = 30,
    top_n: int = 8,
    enrich_top_k: int = 15,
    query_variants: int = 3,
    comparison_enabled: bool = True,
) -> RepoSearchState:
    return RepoSearchState(
        search_id=search_id,
        mode=mode,
        ui_language=ui_language,
        query=query,
        filters=dict(filters or {}),
        authed=bool(authed),
        max_candidates=int(max_candidates),
        top_n=int(top_n),
        enrich_top_k=int(enrich_top_k),
        query_variants=int(query_variants),
        comparison_enabled=bool(comparison_enabled),
        intent="",
        queries=[],
        candidates=[],
        rate_limited=False,
        enriched=[],
        ranked_repos=[],
        cards=[],
        comparison={},
        errors=[],
    )
