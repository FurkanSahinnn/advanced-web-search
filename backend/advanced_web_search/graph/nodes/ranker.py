"""
Ranker node — multi-signal scoring + keep/drop decision.

Candidates are grouped by subtopic and scored against that subtopic's question.
Each score breakdown is persisted, streamed to the UI, and merged back into the
candidate dict. Only kept sources flow downstream to synthesis.
"""

from __future__ import annotations

import asyncio
from typing import Any

from ...db import repositories
from ...embeddings import reranker
from ...scoring.ranker import score_sources
from ...sources import integrity
from ...sources.scope import Scope
from ..events import emit
from ..run_manager import load_json
from .common import ensure_models, traced

# What a notice does to a source's score. The source stays in the list, at the end of it:
# dropping it silently would hide from the reader that it exists and was retracted.
_INTEGRITY_FACTOR = {"retracted": 0.25, "concern": 0.6}
# The user asked for a period and nobody knows whether this source belongs to it.
_UNDATED_FACTOR = 0.8
# DOIs looked up per pass, best sources first.
_MAX_LOOKUPS = 80


async def _check_integrity(run_id: int, kept: list[dict]) -> None:
    """Set ``integrity`` on the kept sources, asking the registers about their DOIs."""
    try:
        rows = {r["id"]: r for r in await asyncio.to_thread(repositories.get_sources, run_id)}
    except Exception:
        rows = {}
    known: dict[int, dict] = {}
    wanted: dict[int, str] = {}
    for src in sorted(kept, key=lambda s: float(s.get("final_score") or 0), reverse=True):
        stored = load_json((rows.get(src["id"]) or {}).get("integrity"))
        # ``looked_up`` tells a finished lookup from what a connector mentioned in passing.
        known[src["id"]] = stored
        doi = integrity.doi_of_source(src)
        if doi and not stored.get("looked_up") and len(wanted) < _MAX_LOOKUPS:
            wanted[src["id"]] = doi
    found = await integrity.look_up(wanted.values()) if wanted else {}
    changed: dict[int, dict] = {}
    for src in kept:
        sid = src["id"]
        rec = integrity.merge(known[sid] or None, integrity.from_title(src.get("title")))
        if sid in wanted:
            rec = integrity.merge(rec, found.get(wanted[sid])) or integrity.record()
            rec = {**rec, "looked_up": bool(found.get(wanted[sid], {}).get("checked"))}
        elif known[sid].get("looked_up"):
            rec = {**(rec or integrity.record()), "looked_up": True}
        src["integrity"] = rec
        if rec and rec != known[sid]:
            changed[sid] = rec
    if changed:
        await asyncio.to_thread(repositories.set_source_integrity, changed)
    flagged = [s for s in kept if integrity.status_of(s["integrity"])]
    if wanted or flagged:
        emit("log", run_id, node="ranker",
             message=f"checked {sum(1 for r in found.values() if r['checked'])} of {len(wanted)} "
                     f"DOIs for retractions; {len(flagged)} kept source(s) have a notice")


def _penalize(breakdown: dict, status: str | None, undated: bool) -> None:
    factor = _INTEGRITY_FACTOR.get(status or "", 1.0) * (_UNDATED_FACTOR if undated else 1.0)
    if factor == 1.0:
        return
    breakdown["final_score"] = round(float(breakdown.get("final_score") or 0) * factor, 4)
    breakdown["match_score"] = round(breakdown["final_score"] * 100)
    notes = {"integrity": status, "date": "unknown" if undated else None}
    breakdown["detail"] = {
        **(breakdown.get("detail") or {}), **{k: v for k, v in notes.items() if v},
    }


def _dedup_by_id(cands: list[dict]) -> list[dict]:
    """Collapse duplicate candidate dicts by source id (first wins).

    ``subtopic_ids`` collects every sub-question the source was found for, so that it
    counts as coverage for all of them. Candidates without an id are kept as-is
    (cannot be keyed). Idempotent.
    """
    out: list[dict] = []
    seen: dict = {}
    for c in cands:
        if not isinstance(c, dict):
            continue
        cid = c.get("id")
        if cid is None:
            out.append(c)
            continue
        topics = c.get("subtopic_ids") or [c.get("subtopic_id")]
        if cid in seen:
            first = seen[cid]
            first["subtopic_ids"] += [
                t for t in topics if t is not None and t not in first["subtopic_ids"]
            ]
            for k in ("abstract", "full_text", "venue", "published_date", "cited_by_count"):
                if first.get(k) is None:  # another provider may know more about it
                    first[k] = c.get(k)
            continue
        seen[cid] = {**c, "subtopic_ids": [t for t in topics if t is not None]}
        out.append(seen[cid])
    return out


@traced("ranker")
async def ranker(state: dict) -> dict:
    run_id = state["run_id"]
    emit("node_started", run_id, node="ranker", message="Scoring sources")

    # Candidates accumulate across research rounds via the additive reducer, so
    # the same source can appear more than once. Dedup by source id up front so
    # each source is scored once and ranked_sources holds no duplicates.
    raw_candidates = list(state.get("candidates") or [])
    candidates = _dedup_by_id(raw_candidates)
    subtopics = list(state.get("subtopics") or [])
    weights = state.get("weights") or {}
    keep_threshold = float(state.get("keep_threshold", 0.45))

    emit("log", run_id, node="ranker",
         message=f"ranking {len(candidates)} sources (keep>= {keep_threshold})")

    # subtopic_id -> question
    question_of: dict[Any, str] = {}
    for s in subtopics:
        if s.get("id") is not None:
            question_of[s["id"]] = str(s.get("question") or "")

    # group candidates by subtopic_id
    groups: dict[Any, list[dict]] = {}
    for c in candidates:
        groups.setdefault(c.get("subtopic_id"), []).append(c)

    kept_list: list[dict] = []
    scored: list[tuple[Any, dict]] = []  # (subtopic id, result)
    errors: list[str] = []
    scored_any = False
    # Per-subtopic absolute rerank confidence (mean of the top-k sources'
    # batch-independent cross-encoder relevance prob), surfaced to the gap node
    # for CRAG sufficiency grading. Keyed by str(subtopic_id) so it stays
    # msgpack/JSON-safe in the checkpointed state. Empty when the reranker is
    # degraded (no absolute signal) — the gap node then falls back
    # to the source-count proxy.
    rerank_confidence: dict[str, float] = {}

    if groups:
        await ensure_models(run_id, "ranker", ["rerank"])

    for subtopic_id, group in groups.items():
        query = question_of.get(subtopic_id, "")
        try:
            results = await score_sources(
                query=query,
                sources=group,
                weights=weights,
                keep_threshold=keep_threshold,
            )
            scored_any = True
        except Exception as exc:
            errors.append(f"ranker[{subtopic_id}]: score_sources failed: {exc}")
            continue

        # Aggregate the absolute rerank confidence for this subtopic: the mean of
        # the top-3 sources' rerank_abs answers "did retrieval surface at least a
        # few genuinely on-topic documents?" — robust to one strong source and to
        # a long tail of weak ones. Absent unless a real cross-encoder ran.
        abs_vals = [
            float(v)
            for r in results
            if isinstance((v := ((r.get("breakdown") or {}).get("detail") or {})
                           .get("rerank_abs")), (int, float))
        ]
        if abs_vals and subtopic_id is not None:
            abs_vals.sort(reverse=True)
            top = abs_vals[:3]
            rerank_confidence[str(subtopic_id)] = round(sum(top) / len(top), 4)

        scored += [(subtopic_id, r) for r in results]

    by_id = {c.get("id"): c for c in candidates}
    for subtopic_id, r in scored:
        breakdown = r.get("breakdown") or {}
        if breakdown.get("kept", True):
            base = dict(by_id.get(r.get("source_id")) or {})
            base.update(breakdown)
            base["id"] = r.get("source_id")
            base["subtopic_id"] = subtopic_id
            kept_list.append(base)

    # Before the scores are shown, because a retraction changes them.
    try:
        await _check_integrity(run_id, [s for s in kept_list if s["id"] is not None])
    except Exception as exc:
        errors.append(f"ranker: checking for retractions failed: {exc}")
    notices = {s["id"]: s.get("integrity") for s in kept_list}
    dated = Scope.of(state.get("scope")).dated
    undated = {i for i, c in by_id.items() if dated and not c.get("published_date")}
    for s in kept_list:
        _penalize(s, integrity.status_of(s.get("integrity")), s["id"] in undated)
    kept_list.sort(key=lambda s: integrity.status_of(s.get("integrity")) == "retracted")

    for _, r in scored:
        source_id = r.get("source_id")
        breakdown = r.get("breakdown") or {}
        rec = notices.get(source_id)
        _penalize(breakdown, integrity.status_of(rec), source_id in undated)
        if source_id is not None:
            try:
                await asyncio.to_thread(repositories.upsert_score, source_id, breakdown)
            except Exception:
                pass
        emit("source_scored", run_id, node="ranker", source_id=source_id, score=breakdown,
             kept=bool(breakdown.get("kept", True)), integrity=integrity.public(rec))

    # Surface a silent quality collapse: if scoring ran the reranker but it had
    # degraded to lexical mode, the dominant 0.40 relevance signal was just
    # shared words. Read the mode AFTER scoring (a no-op load-free check) and
    # tell the trace + the report scorecard so the drop isn't invisible. Gate on
    # scored_any so a run where every group failed to score (reranker never
    # invoked) isn't mislabeled as degraded.
    degraded = scored_any and reranker.current_mode() == "lexical"
    if degraded:
        emit("log", run_id, node="ranker",
             message="reranker unavailable — relevance ranking degraded to shared words",
             degraded=True)

    out: dict = {"ranked_sources": _dedup_by_id(kept_list), "reranker_degraded": degraded}
    if rerank_confidence:
        out["rerank_confidence"] = rerank_confidence
    if errors:
        out["errors"] = errors
    return out
