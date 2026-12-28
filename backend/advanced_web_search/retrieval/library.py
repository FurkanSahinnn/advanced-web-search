"""Searching without a run: the sources of the web, and what earlier runs have stored."""

from __future__ import annotations

import asyncio
import dataclasses
import re
from typing import Optional

from ..db import database as db
from ..embeddings import reranker
from ..scoring.ranker import penalize, score_sources
from ..sources import integrity, registry
from ..sources.scope import Scope
from ..utils.text import fold_text, truncate
from .dedup import dedup_candidates
from .vector_store import _sanitize_fts

# Someone waits for the answer, so nothing here may take as long as it does in a run.
_PROVIDER_TIMEOUT = 15.0
_MODEL_TIMEOUT = 10.0
_LOOKUP_TIMEOUT = 8.0
_PER_PROVIDER = 8
_SNIPPET_CHARS = 500
_REPORTS_SCANNED = 300


async def search_sources(
    query: str, *, limit: int, scope: Scope, weights: dict, language: Optional[str] = None
) -> dict:
    """The best hits of all providers, scored like the sources of a run but without an LLM."""
    found = await registry.search_all(
        query, scope=scope, language=language, timeout=_PROVIDER_TIMEOUT,
        per_provider_limit=max(_PER_PROVIDER, min(limit, 20)),
    )
    hits = [dataclasses.asdict(c) for c in dedup_candidates(found)]
    use_model = await _model_ready()
    for i, hit in enumerate(hits):
        hit["id"] = i
    results = await score_sources(query, hits, weights, 0.0, use_model=use_model)
    scores = {r["source_id"]: r["breakdown"] for r in results}
    for hit in hits:
        hit["breakdown"] = scores.get(hit["id"]) or {}
        hit["integrity"] = integrity.merge(hit["integrity"], integrity.from_title(hit["title"]))
    ranked = sorted(hits, key=_score, reverse=True)

    # A few more than asked for, because a retraction moves a hit down.
    top = ranked[:limit + 5]
    dois = {h["id"]: doi for h in top if (doi := integrity.doi_of_source(h))}
    try:
        notices = await asyncio.wait_for(integrity.look_up(dois.values()), _LOOKUP_TIMEOUT)
    except TimeoutError:
        notices = {}
    for hit in top:
        hit["integrity"] = integrity.merge(hit["integrity"], notices.get(dois.get(hit["id"], "")))
        penalize(hit["breakdown"], integrity.status_of(hit["integrity"]),
                 scope.dated and not hit["published_date"])
    top.sort(key=_score, reverse=True)
    return {
        "total": len(hits),
        "ranking": "model" if use_model else "words",
        "results": [
            {**{k: h[k] for k in ("title", "url", "kind", "provider", "authors", "venue",
                                  "published_date", "doi", "cited_by_count", "is_oa")},
             "snippet": truncate(h["abstract"] or h["full_text"] or "", _SNIPPET_CHARS),
             "evidence_type": h["breakdown"].get("evidence_type") or "unknown",
             "match_score": int(h["breakdown"].get("match_score") or 0),
             "integrity": integrity.public(h["integrity"])}
            for h in top[:limit]
        ],
    }


def _score(hit: dict) -> float:
    return float(hit["breakdown"].get("final_score") or 0.0)


async def _model_ready() -> bool:
    """Whether the reranker can be used right now. Never starts a download."""
    if reranker.is_loaded():
        return True
    try:
        return await asyncio.wait_for(asyncio.to_thread(reranker.load, False), _MODEL_TIMEOUT)
    except TimeoutError:  # it goes on loading and will be there next time
        return False


# --------------------------------------------------------------------------- #
# The library
# --------------------------------------------------------------------------- #

def search_stored(query: str, limit: int) -> list[dict]:
    """Passages of stored sources and reports that share words with the query, best first.

    Reports come first: they are few, and they are what the user already concluded.
    """
    reports = _search_reports(query, max(1, limit // 3))
    return reports + _search_chunks(query, limit - len(reports))


def _search_chunks(query: str, limit: int) -> list[dict]:
    match = _sanitize_fts(query)
    if not match or limit < 1:
        return []
    # The same page is often found by several runs: only its best passage counts.
    rows = db.get_conn().execute(
        """SELECT s.run_id, p.root_query AS question, s.id AS source_id, s.title, s.url,
                  s.canonical_id, s.integrity, COALESCE(c.raw_text, c.text) AS text
           FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.rowid
           JOIN sources s ON s.id=c.source_id JOIN runs r ON r.id=s.run_id
           JOIN projects p ON p.id=r.project_id
           WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?""", (match, limit * 8),
    ).fetchall()
    out: dict[str, dict] = {}
    for row in map(dict, rows):
        out.setdefault(row.pop("canonical_id"), row)
    return list(out.values())[:limit]


def _search_reports(query: str, limit: int) -> list[dict]:
    words = {w for w in re.findall(r"\w+", fold_text(query)) if len(w) > 2}
    if not words:
        return []
    rows = db.get_conn().execute(
        """SELECT r.run_id, p.root_query AS question, r.markdown FROM reports r
           JOIN runs ON runs.id=r.run_id JOIN projects p ON p.id=runs.project_id
           ORDER BY r.id DESC LIMIT ?""", (_REPORTS_SCANNED,),
    ).fetchall()
    best: dict[int, tuple[float, dict]] = {}
    for row in rows:
        for passage in re.split(r"\n\s*\n", row["markdown"] or ""):
            text = fold_text(passage)
            share = sum(1 for w in words if w in text) / len(words)
            # Headings repeat the question; most of the words must be there to matter.
            if share > 0.5 and not passage.lstrip().startswith("#") \
                    and share > best.get(row["run_id"], (0.0, {}))[0]:
                best[row["run_id"]] = (share, {
                    "run_id": row["run_id"], "question": row["question"], "text": passage.strip()})
    ranked = sorted(best.values(), key=lambda b: (b[0], b[1]["run_id"]), reverse=True)
    return [hit for _, hit in ranked[:limit]]
