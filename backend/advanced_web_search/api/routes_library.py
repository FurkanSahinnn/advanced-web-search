"""Search without a run, and what earlier runs have stored (used by the MCP server)."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, Query

from ..db import repositories
from ..graph import runner
from ..graph.run_manager import load_json
from ..models.schemas import (
    LibraryHit,
    LibraryRun,
    RunProgress,
    SearchRequest,
    SearchResults,
)
from ..retrieval import library
from ..sources import integrity
from ..sources.scope import Scope

router = APIRouter(tags=["library"])


@router.post("/search", response_model=SearchResults)
async def search(body: SearchRequest) -> SearchResults:
    """Search the web and the scholarly indexes once and score the hits. Stores nothing."""
    weights = (await asyncio.to_thread(runner.resolve_config, {}))["weights"]
    scope = Scope.of(body.scope.model_dump(mode="json") if body.scope else None)
    return SearchResults(**await library.search_sources(
        body.query.strip(), limit=body.limit, scope=scope, weights=weights, language=body.language))


@router.get("/library/search", response_model=list[LibraryHit])
async def search_library(
    q: str = Query(min_length=2, max_length=500), limit: int = Query(default=10, ge=1, le=50)
) -> list[LibraryHit]:
    """Passages of stored sources and reports that share words with ``q``."""
    hits = await asyncio.to_thread(library.search_stored, q, limit)
    return [LibraryHit(**{**h, "integrity": integrity.public(load_json(h.get("integrity")))})
            for h in hits]


@router.get("/library/runs", response_model=list[LibraryRun])
async def list_runs(
    limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0)
) -> list[LibraryRun]:
    rows = await asyncio.to_thread(repositories.list_library_runs, limit, offset)
    return [LibraryRun(**r) for r in rows]


@router.get("/runs/{run_id}/progress", response_model=RunProgress)
async def run_progress(run_id: int) -> RunProgress:
    row = await asyncio.to_thread(repositories.run_progress, run_id)
    if not row:
        raise HTTPException(status_code=404, detail="run not found")
    return RunProgress(**row)
