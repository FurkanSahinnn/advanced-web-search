"""
Data-access layer. All SQL lives here; nodes/api never write raw SQL.

Functions are synchronous (sqlite3); async callers should wrap them with
`asyncio.to_thread(...)`. Writes go through `db.tx()` (serialized + committed).
Sources/authors JSON-encode list fields. Row dicts mirror the schemas DTOs
loosely (the API maps them into Pydantic models).
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any, Optional

from .database import get_conn, run_in_tx, tx


def _row(r: sqlite3.Row | None) -> Optional[dict]:
    return dict(r) if r is not None else None


def _rows(rs) -> list[dict]:
    return [dict(r) for r in rs]


# --------------------------------------------------------------------------- #
# Projects
# --------------------------------------------------------------------------- #

def create_project(title: str, root_query: str, language: str = "auto",
                   report_languages: Optional[list[str]] = None) -> int:
    rl = json.dumps(report_languages, ensure_ascii=False) if report_languages is not None else None
    with tx() as c:
        cur = c.execute(
            "INSERT INTO projects(title, root_query, language, report_languages) VALUES(?,?,?,?)",
            (title, root_query, language, rl),
        )
        return int(cur.lastrowid)


def get_project(project_id: int) -> Optional[dict]:
    return _row(get_conn().execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())


def list_projects(limit: int = 100) -> list[dict]:
    return _rows(get_conn().execute(
        "SELECT * FROM projects ORDER BY created_at DESC LIMIT ?", (limit,)
    ).fetchall())


def set_project_status(project_id: int, status: str) -> None:
    with tx() as c:
        c.execute(
            "UPDATE projects SET status=?, updated_at=datetime('now') WHERE id=?",
            (status, project_id),
        )


def delete_project(project_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM projects WHERE id=?", (project_id,))


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #

def create_run(project_id: int) -> dict:
    thread_id = uuid.uuid4().hex
    with tx() as c:
        cur = c.execute(
            "INSERT INTO runs(project_id, thread_id, status) VALUES(?,?, 'running')",
            (project_id, thread_id),
        )
        run_id = int(cur.lastrowid)
    return {"id": run_id, "project_id": project_id, "thread_id": thread_id, "status": "running"}


def get_run(run_id: int) -> Optional[dict]:
    return _row(get_conn().execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())


def get_run_by_thread(thread_id: str) -> Optional[dict]:
    return _row(get_conn().execute("SELECT * FROM runs WHERE thread_id=?", (thread_id,)).fetchone())


def latest_run_for_project(project_id: int) -> Optional[dict]:
    return _row(get_conn().execute(
        "SELECT * FROM runs WHERE project_id=? ORDER BY id DESC LIMIT 1", (project_id,)
    ).fetchone())


def set_run_status(run_id: int, status: str, error: Optional[str] = None) -> None:
    finished = status in ("done", "error", "cancelled")
    with tx() as c:
        c.execute(
            "UPDATE runs SET status=?, error=?, finished_at=CASE WHEN ? THEN datetime('now') ELSE finished_at END WHERE id=?",
            (status, error, finished, run_id),
        )


def add_run_cost(run_id: int, cost: dict) -> None:
    """Accumulate one stream pass's LLM token/cost totals onto the run.

    Additive (COALESCE + add) so a HITL run that streams in two passes — the
    paused planner/moderator pass, then the post-approval pass — ends with the
    full run total rather than just the last pass. Best-effort; missing keys
    default to 0.
    """
    if not isinstance(cost, dict):
        return
    ti = int(cost.get("prompt_tokens", 0) or 0)
    to = int(cost.get("completion_tokens", 0) or 0)
    usd = float(cost.get("cost_usd", 0.0) or 0.0)
    calls = int(cost.get("calls", 0) or 0)
    with tx() as c:
        c.execute(
            "UPDATE runs SET tokens_in=COALESCE(tokens_in,0)+?, "
            "tokens_out=COALESCE(tokens_out,0)+?, cost_usd=COALESCE(cost_usd,0)+?, "
            "llm_calls=COALESCE(llm_calls,0)+? WHERE id=?",
            (ti, to, usd, calls, run_id),
        )


def checkpoint_wal() -> None:
    """Checkpoint + TRUNCATE the shared WAL to reclaim disk after a run.

    The LangGraph checkpointer re-serializes the whole accumulating ResearchState
    to ``lumina.db``'s WAL on every super-step and never truncates it, so a deep
    run leaves a large WAL on disk. A passive auto-checkpoint only resets the
    WAL's write position; ``wal_checkpoint(TRUNCATE)`` shrinks the file itself.
    Runs through the serialized proxy (so no other statement interleaves) and
    OUTSIDE a transaction (a checkpoint cannot run inside ``BEGIN IMMEDIATE``).
    Best-effort housekeeping: if a concurrent reader blocks a full truncate
    SQLite reclaims what it can and the next checkpoint finishes the rest — never
    fatal, never raises.
    """
    try:
        get_conn().execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except Exception:
        pass


# --------------------------------------------------------------------------- #
# Subtopics
# --------------------------------------------------------------------------- #

def replace_subtopics(project_id: int, nodes: list[dict]) -> list[dict]:
    """Replace the project's decomposition with `nodes` (id field is reassigned).

    Each node: {temp_id, parent_temp_id, question, perspective, rationale, depth, ord}.
    Returns the inserted nodes with real ids and a temp_id->id map applied to parents.

    This DELETE-then-reinsert rebuild shares the WAL file with the LangGraph
    checkpointer, so it runs through ``run_in_tx`` which re-executes the whole
    transaction on a transient ``database is locked`` collision (a partial
    failure that left zero subtopics would derail the run).
    """
    def _do(c: sqlite3.Connection) -> list[dict]:
        c.execute("DELETE FROM subtopics WHERE project_id=?", (project_id,))
        id_map: dict[Any, int] = {}
        ordered = sorted(nodes, key=lambda n: (n.get("depth", 0), n.get("ord", 0)))
        out: list[dict] = []
        for n in ordered:
            parent_real = id_map.get(n.get("parent_temp_id")) if n.get("parent_temp_id") is not None else None
            cur = c.execute(
                """INSERT INTO subtopics(project_id, parent_id, question, perspective, rationale, depth, ord, approved, status)
                   VALUES(?,?,?,?,?,?,?,?, 'pending')""",
                (project_id, parent_real, n["question"], n.get("perspective"),
                 n.get("rationale"), n.get("depth", 0), n.get("ord", 0),
                 1 if n.get("approved") else 0),
            )
            real_id = int(cur.lastrowid)
            if n.get("temp_id") is not None:
                id_map[n["temp_id"]] = real_id
            out.append({**n, "id": real_id, "parent_id": parent_real})
        return out

    return run_in_tx(_do)


def add_subtopics(project_id: int, nodes: list[dict]) -> list[dict]:
    """Append NEW subtopics without disturbing existing rows/ids.

    Each node: {parent_id, question, perspective, rationale, depth, ord, approved}.
    `parent_id` (when given) must be an already-persisted subtopic id. Returns the
    inserted nodes with their freshly assigned real ids. Used by the iterative
    gap loop to add follow-up sub-questions mid-run while keeping prior subtopic
    ids (and the sources/scores that reference them) stable.

    Runs through ``run_in_tx`` so a transient WAL-writer collision with the
    checkpointer is retried rather than silently dropping a follow-up round.
    """
    def _do(c: sqlite3.Connection) -> list[dict]:
        out: list[dict] = []
        for n in nodes:
            cur = c.execute(
                """INSERT INTO subtopics(project_id, parent_id, question, perspective, rationale, depth, ord, approved, status)
                   VALUES(?,?,?,?,?,?,?,?, 'pending')""",
                (project_id, n.get("parent_id"), n["question"], n.get("perspective"),
                 n.get("rationale"), n.get("depth", 0), n.get("ord", 0),
                 1 if n.get("approved") else 0),
            )
            out.append({**n, "id": int(cur.lastrowid)})
        return out

    return run_in_tx(_do)


def get_subtopics(project_id: int) -> list[dict]:
    return _rows(get_conn().execute(
        "SELECT * FROM subtopics WHERE project_id=? ORDER BY depth, ord, id", (project_id,)
    ).fetchall())


def set_subtopic_approval(project_id: int, approved_ids: set[int], deleted_ids: set[int]) -> None:
    with tx() as c:
        if deleted_ids:
            c.executemany("DELETE FROM subtopics WHERE id=? AND project_id=?",
                          [(i, project_id) for i in deleted_ids])
        c.execute("UPDATE subtopics SET approved=0 WHERE project_id=?", (project_id,))
        if approved_ids:
            c.executemany("UPDATE subtopics SET approved=1 WHERE id=? AND project_id=?",
                          [(i, project_id) for i in approved_ids])


def set_subtopic_status(subtopic_id: int, status: str) -> None:
    with tx() as c:
        c.execute("UPDATE subtopics SET status=? WHERE id=?", (status, subtopic_id))


# --------------------------------------------------------------------------- #
# Sources / chunks / scores
# --------------------------------------------------------------------------- #

def upsert_source(run_id: int, cand: dict) -> int:
    """Insert a source, or complete the stored one, by (run_id, canonical_id). Returns its id.

    The same work is often found again by another provider or sub-question. Fields the
    first hit lacked are filled in, and longer text replaces shorter text.
    """
    authors = json.dumps(cand.get("authors") or [], ensure_ascii=False)
    raw = json.dumps(cand.get("raw") or {}, ensure_ascii=False)[:200_000]

    def _do(c: sqlite3.Connection) -> int:
        existing = c.execute(
            "SELECT * FROM sources WHERE run_id=? AND canonical_id=?",
            (run_id, cand["canonical_id"]),
        ).fetchone()
        if existing:
            changes: dict[str, Any] = {
                k: cand[k] for k in ("venue", "published_date", "pdf_url", "cited_by_count")
                if existing[k] is None and cand.get(k) is not None
            }
            for k in ("abstract", "full_text"):
                if len(cand.get(k) or "") > len(existing[k] or ""):
                    changes[k] = cand[k]
            if json.loads(existing["authors"] or "[]") == [] and cand.get("authors"):
                changes["authors"] = authors
            if changes:
                sets = ", ".join(f"{k}=?" for k in changes)
                c.execute(f"UPDATE sources SET {sets} WHERE id=?", (*changes.values(), existing["id"]))
            return int(existing["id"])
        cur = c.execute(
            """INSERT INTO sources(run_id, subtopic_id, canonical_id, kind, provider, title,
               authors, venue, published_date, url, pdf_url, abstract, full_text,
               cited_by_count, is_oa, raw)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, cand.get("subtopic_id"), cand["canonical_id"], cand.get("kind", "web"),
             cand.get("provider"), cand.get("title"), authors, cand.get("venue"),
             cand.get("published_date"), cand.get("url"), cand.get("pdf_url"),
             cand.get("abstract"), cand.get("full_text"), cand.get("cited_by_count"),
             1 if cand.get("is_oa") else 0, raw),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def set_source_fulltext(source_id: int, full_text: str) -> None:
    with tx() as c:
        c.execute("UPDATE sources SET full_text=? WHERE id=?", (full_text, source_id))


def sync_chunks(
    source_id: int, texts: list[str], raw_texts: list[str]
) -> tuple[list[int], list[int]]:
    """Make the source's chunks equal to ``texts``. Returns (chunk ids, removed ids).

    ``texts`` is what gets indexed (with the source's title in front of each chunk),
    ``raw_texts`` the bare chunk that is shown and quoted. Chunks with the same text
    are left alone, so indexing a source again costs nothing.
    """
    def _do(c: sqlite3.Connection) -> tuple[list[int], list[int]]:
        old = c.execute(
            "SELECT id, text FROM chunks WHERE source_id=? ORDER BY ordinal, id", (source_id,)
        ).fetchall()
        if [o["text"] for o in old] == texts:
            return [int(o["id"]) for o in old], []
        c.execute("DELETE FROM chunks WHERE source_id=?", (source_id,))
        ids = [
            int(c.execute(
                "INSERT INTO chunks(source_id, ordinal, text, raw_text) VALUES(?,?,?,?)",
                (source_id, i, text, raw),
            ).lastrowid)
            for i, (text, raw) in enumerate(zip(texts, raw_texts))
        ]
        return ids, [int(o["id"]) for o in old]

    return run_in_tx(_do)


def upsert_score(source_id: int, b: dict) -> None:
    def _do(c: sqlite3.Connection) -> None:
        c.execute(
            """INSERT INTO source_scores(source_id, relevance, authority, recency, citation_impact,
                 evidence, final_score, match_score, evidence_type, kept, why_kept, breakdown)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(source_id) DO UPDATE SET
                 relevance=excluded.relevance, authority=excluded.authority, recency=excluded.recency,
                 citation_impact=excluded.citation_impact, evidence=excluded.evidence,
                 final_score=excluded.final_score, match_score=excluded.match_score,
                 evidence_type=excluded.evidence_type, kept=excluded.kept,
                 why_kept=excluded.why_kept, breakdown=excluded.breakdown""",
            (source_id, b.get("relevance", 0), b.get("authority", 0), b.get("recency", 0),
             b.get("citation_impact", 0), b.get("evidence", 0), b.get("final_score", 0),
             int(b.get("match_score", 0)), b.get("evidence_type", "unknown"),
             1 if b.get("kept", True) else 0, b.get("why_kept", ""),
             json.dumps(b.get("detail") or {}, ensure_ascii=False)),
        )

    run_in_tx(_do)


def get_sources(run_id: int, kept_only: bool = False) -> list[dict]:
    sql = """SELECT s.*, sc.relevance, sc.authority, sc.recency, sc.citation_impact, sc.evidence,
                    sc.final_score, sc.match_score, sc.evidence_type, sc.kept, sc.why_kept, sc.breakdown
             FROM sources s LEFT JOIN source_scores sc ON sc.source_id = s.id
             WHERE s.run_id=?"""
    if kept_only:
        sql += " AND COALESCE(sc.kept,1)=1"
    sql += " ORDER BY COALESCE(sc.final_score,0) DESC"
    return _rows(get_conn().execute(sql, (run_id,)).fetchall())


def get_source(source_id: int) -> Optional[dict]:
    return _row(get_conn().execute("SELECT * FROM sources WHERE id=?", (source_id,)).fetchone())


# --------------------------------------------------------------------------- #
# Claims / citations / report
# --------------------------------------------------------------------------- #

def delete_claims(run_id: int) -> None:
    """Remove a run's claims (citations cascade via ON DELETE CASCADE).

    Each synthesizer pass rebuilds the claim set from the CURRENT report, so a
    re-synthesis (the fatal loop or the entailment re-research loop) must clear
    the prior pass's claims first. Otherwise ``get_claims`` returns stale + fresh
    claims and the grounding share, the verifier's citation budget, and
    re-research targeting are all computed over duplicates.
    """
    with tx() as c:
        c.execute("DELETE FROM claims WHERE run_id=?", (run_id,))


def insert_claim(run_id: int, subtopic_id: Optional[int], text: str, status: str = "supported") -> int:
    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "INSERT INTO claims(run_id, subtopic_id, text, status) VALUES(?,?,?,?)",
            (run_id, subtopic_id, text, status),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def insert_citation(claim_id: int, source_id: int, *, stance: str = "supporting",
                    supporting_quote: Optional[str] = None, verified: bool = False,
                    dead_link: bool = False) -> int:
    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            """INSERT INTO citations(claim_id, source_id, stance, supporting_quote, verified, dead_link)
               VALUES(?,?,?,?,?,?)""",
            (claim_id, source_id, stance, supporting_quote, 1 if verified else 0, 1 if dead_link else 0),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def update_citation_verdict(citation_id: int, *, verified: bool, dead_link: bool,
                            stance: Optional[str] = None, quote: Optional[str] = None,
                            support: Optional[str] = None,
                            support_score: Optional[float] = None) -> None:
    # `verified`/`dead_link` are link-liveness; `support`/`support_score` are the
    # claim<->source entailment verdict (kept distinct). COALESCE preserves any
    # existing value when a field is passed as None.
    with tx() as c:
        c.execute(
            """UPDATE citations SET verified=?, dead_link=?,
               stance=COALESCE(?, stance), supporting_quote=COALESCE(?, supporting_quote),
               support=COALESCE(?, support), support_score=COALESCE(?, support_score)
               WHERE id=?""",
            (1 if verified else 0, 1 if dead_link else 0, stance, quote,
             support, support_score, citation_id),
        )


def set_claim_status(claim_id: int, status: str) -> None:
    with tx() as c:
        c.execute("UPDATE claims SET status=? WHERE id=?", (status, claim_id))


def get_claims(run_id: int) -> list[dict]:
    claims = _rows(get_conn().execute(
        "SELECT * FROM claims WHERE run_id=? ORDER BY id", (run_id,)
    ).fetchall())
    for cl in claims:
        cl["citations"] = _rows(get_conn().execute(
            "SELECT * FROM citations WHERE claim_id=?", (cl["id"],)
        ).fetchall())
    return claims


def save_report(run_id: int, markdown: str, *, language: str = "en", ord: int = 0,
                consensus_summary: str = "", disagreements: Optional[str] = None,
                comprehensiveness: float = 0.0,
                certainty: float = 0.0, ref_ids: Optional[list[int]] = None) -> int:
    # `ref_ids` is the [n]->source-id mapping (n == index+1) persisted as JSON so
    # clients/exports can resolve inline citation markers exactly. None for older
    # callers/runs that didn't compute it. `disagreements` is the conflict
    # counterpart to `consensus_summary` (both free text, may be empty).
    refs_json = json.dumps(ref_ids, ensure_ascii=False) if ref_ids is not None else None

    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            """INSERT INTO reports(run_id, markdown, language, ord, consensus_summary,
                                   disagreements, comprehensiveness, certainty, ref_ids)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (run_id, markdown, language, ord, consensus_summary, disagreements,
             comprehensiveness, certainty, refs_json),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def update_report_grounding(run_id: int, certainty: Optional[float],
                            grounding: Optional[dict]) -> None:
    """Rewrite a run's reports with post-verification grounding.

    The verifier runs AFTER the synthesizer saved the reports, so it patches the
    grounding-weighted `certainty` (the share of claims whose cited source text
    actually entails them) and the per-verdict breakdown onto every language row
    of the run. `certainty=None` leaves the existing value untouched (COALESCE).
    """
    g_json = json.dumps(grounding, ensure_ascii=False) if grounding is not None else None
    with tx() as c:
        c.execute(
            "UPDATE reports SET certainty=COALESCE(?, certainty), grounding=? WHERE run_id=?",
            (certainty, g_json, run_id),
        )


def update_report_quality(run_id: int, quality: Optional[dict]) -> None:
    """Patch the post-verification quality scorecard onto a run's reports.

    Like ``update_report_grounding``, the verifier runs after the synthesizer
    saved the rows, so it writes the reference-free quality scorecard JSON onto
    every language row of the run. ``quality=None`` clears it (rare).
    """
    q_json = json.dumps(quality, ensure_ascii=False) if quality is not None else None
    with tx() as c:
        c.execute("UPDATE reports SET quality=? WHERE run_id=?", (q_json, run_id))


def get_report(run_id: int, language: Optional[str] = None) -> Optional[dict]:
    """Latest report for a run. With ``language`` -> that language's latest row;
    without -> the primary report (lowest ``ord``, then newest)."""
    if language is not None:
        return _row(get_conn().execute(
            "SELECT * FROM reports WHERE run_id=? AND language=? ORDER BY id DESC LIMIT 1",
            (run_id, language),
        ).fetchone())
    return _row(get_conn().execute(
        "SELECT * FROM reports WHERE run_id=? ORDER BY ord ASC, id DESC LIMIT 1", (run_id,)
    ).fetchone())


def get_reports(run_id: int) -> list[dict]:
    """Latest report row per language for a run, primary-first (by ``ord``)."""
    return _rows(get_conn().execute(
        """SELECT r.* FROM reports r
           JOIN (SELECT language, MAX(id) AS mid FROM reports WHERE run_id=? GROUP BY language) m
             ON r.id = m.mid
           ORDER BY r.ord ASC, r.id ASC""",
        (run_id,),
    ).fetchall())


# --------------------------------------------------------------------------- #
# Research trail (issued queries)
# --------------------------------------------------------------------------- #

def add_run_query(run_id: int, subtopic_id: Optional[int], research_round: int,
                  query: str, hits: int = 0) -> int:
    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "INSERT INTO run_queries(run_id, subtopic_id, round, query, hits) VALUES(?,?,?,?,?)",
            (run_id, subtopic_id, int(research_round), query, int(hits)),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def delete_run_queries(run_id: int, research_round: int) -> None:
    """Forget the queries of a round that is about to be run again."""
    with tx() as c:
        c.execute(
            "DELETE FROM run_queries WHERE run_id=? AND round=?", (run_id, research_round)
        )


def get_run_queries(run_id: int) -> list[dict]:
    return _rows(get_conn().execute(
        "SELECT * FROM run_queries WHERE run_id=? ORDER BY id", (run_id,)
    ).fetchall())


# --------------------------------------------------------------------------- #
# Ask-the-Report (grounded follow-up Q&A over a run's own sources)
# --------------------------------------------------------------------------- #

def add_run_ask(run_id: int, question: str, answer: str,
                ref_ids: Optional[list[int]] = None, grounded: bool = True) -> int:
    refs_json = json.dumps(ref_ids, ensure_ascii=False) if ref_ids is not None else None

    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "INSERT INTO run_asks(run_id, question, answer, ref_ids, grounded) VALUES(?,?,?,?,?)",
            (run_id, question, answer, refs_json, 1 if grounded else 0),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def get_run_asks(run_id: int) -> list[dict]:
    return _rows(get_conn().execute(
        "SELECT * FROM run_asks WHERE run_id=? ORDER BY id", (run_id,)
    ).fetchall())


# --------------------------------------------------------------------------- #
# GitHub repo discovery — searches + cards
# --------------------------------------------------------------------------- #

def create_repo_search(*, mode: str = "search", query: Optional[str] = None,
                       intent: Optional[str] = None, filters: Optional[dict] = None,
                       ui_language: str = "tr") -> int:
    filters_json = json.dumps(filters, ensure_ascii=False) if filters is not None else None

    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            """INSERT INTO repo_searches(mode, query, intent, filters, ui_language, status)
               VALUES(?,?,?,?,?, 'created')""",
            (mode, query, intent, filters_json, ui_language),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def get_repo_search(search_id: int, with_cards: bool = True) -> Optional[dict]:
    """A repo search row; with its cards nested under ``cards`` (ordered)."""
    search = _row(get_conn().execute(
        "SELECT * FROM repo_searches WHERE id=?", (search_id,)
    ).fetchone())
    if search is None:
        return None
    if with_cards:
        search["cards"] = _rows(get_conn().execute(
            "SELECT * FROM repo_cards WHERE search_id=? ORDER BY ord, id", (search_id,)
        ).fetchall())
    return search


def list_repo_searches(limit: int = 100) -> list[dict]:
    return _rows(get_conn().execute(
        "SELECT * FROM repo_searches ORDER BY created_at DESC, id DESC LIMIT ?", (limit,)
    ).fetchall())


def set_repo_search_status(search_id: int, status: str, error: Optional[str] = None) -> None:
    with tx() as c:
        c.execute(
            "UPDATE repo_searches SET status=?, error=COALESCE(?, error) WHERE id=?",
            (status, error, search_id),
        )


def update_repo_search(search_id: int, *, intent: Optional[str] = None,
                       comparison: Optional[dict] = None, run_id: Optional[int] = None,
                       filters: Optional[dict] = None) -> None:
    """Patch planner/comparator/ask outputs onto a search (COALESCE keeps existing)."""
    comp_json = json.dumps(comparison, ensure_ascii=False) if comparison is not None else None
    filt_json = json.dumps(filters, ensure_ascii=False) if filters is not None else None
    with tx() as c:
        c.execute(
            """UPDATE repo_searches SET
                 intent=COALESCE(?, intent),
                 comparison=COALESCE(?, comparison),
                 run_id=COALESCE(?, run_id),
                 filters=COALESCE(?, filters)
               WHERE id=?""",
            (intent, comp_json, run_id, filt_json, search_id),
        )


def add_repo_search_cost(search_id: int, cost: dict) -> None:
    """Accumulate one stream pass's LLM token/cost totals onto the search."""
    if not isinstance(cost, dict):
        return
    ti = int(cost.get("prompt_tokens", 0) or 0)
    to = int(cost.get("completion_tokens", 0) or 0)
    usd = float(cost.get("cost_usd", 0.0) or 0.0)
    calls = int(cost.get("calls", 0) or 0)
    with tx() as c:
        c.execute(
            "UPDATE repo_searches SET tokens_in=COALESCE(tokens_in,0)+?, "
            "tokens_out=COALESCE(tokens_out,0)+?, cost_usd=COALESCE(cost_usd,0)+?, "
            "llm_calls=COALESCE(llm_calls,0)+? WHERE id=?",
            (ti, to, usd, calls, search_id),
        )


def reset_repo_search_cost(search_id: int) -> None:
    """Zero a search's cost columns before a (re)run.

    Unlike a HITL research run, a repo search is single-pass: a reconnect that
    re-runs the loopless graph from START must NOT double-count the prior pass's
    tokens/cost, so the runner resets to 0 first and ``add_repo_search_cost``
    accumulates from there.
    """
    with tx() as c:
        c.execute(
            "UPDATE repo_searches SET tokens_in=0, tokens_out=0, cost_usd=0, llm_calls=0 WHERE id=?",
            (search_id,),
        )


def delete_repo_search(search_id: int) -> None:
    """Delete a search + its cards, and the Q&A project/run/sources/chunks that
    ``ask this repo`` lazily created (they live in the research tables, keyed only
    by the search's nullable ``run_id`` with no cascade). Best-effort per step so a
    stray missing row never blocks the delete."""
    row = _row(get_conn().execute(
        "SELECT run_id FROM repo_searches WHERE id=?", (search_id,)
    ).fetchone())
    run_id = (row or {}).get("run_id")
    if run_id:
        rr = _row(get_conn().execute(
            "SELECT project_id FROM runs WHERE id=?", (run_id,)
        ).fetchone())
        project_id = (rr or {}).get("project_id")
        if project_id:
            # Cascades runs -> sources -> chunks (FK ON DELETE CASCADE).
            with tx() as c:
                c.execute("DELETE FROM projects WHERE id=?", (project_id,))
    with tx() as c:
        c.execute("DELETE FROM app_settings WHERE key=?", (f"repo_ask_indexed:{search_id}",))
        c.execute("DELETE FROM repo_searches WHERE id=?", (search_id,))  # cards cascade


def delete_repo_cards(search_id: int) -> None:
    """Clear a search's cards before a (re)insert pass (delete-before-reinsert)."""
    with tx() as c:
        c.execute("DELETE FROM repo_cards WHERE search_id=?", (search_id,))


def _insert_repo_cards(c: sqlite3.Connection, search_id: int, cards: list[dict]) -> list[int]:
    ids: list[int] = []
    for i, card in enumerate(cards):
        topics = json.dumps(card.get("topics") or [], ensure_ascii=False)
        score = json.dumps(card.get("score") or {}, ensure_ascii=False)
        raw = json.dumps(card.get("raw") or {}, ensure_ascii=False)[:200_000]
        cur = c.execute(
            """INSERT INTO repo_cards(
                   search_id, full_name, url, description, stars, forks, open_issues,
                   language, topics, license, pushed_at, created_at_gh, momentum,
                   readme_excerpt, ai_summary, ai_problem, ai_how, ai_when, ai_maturity,
                   why_relevant, score, raw, ord)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (search_id, card.get("full_name") or "", card.get("url") or "",
             card.get("description"), int(card.get("stars", 0) or 0),
             int(card.get("forks", 0) or 0), int(card.get("open_issues", 0) or 0),
             card.get("language"), topics, card.get("license"),
             card.get("pushed_at"), card.get("created_at_gh"), card.get("momentum"),
             card.get("readme_excerpt"), card.get("ai_summary"), card.get("ai_problem"),
             card.get("ai_how"), card.get("ai_when"), card.get("ai_maturity"),
             card.get("why_relevant"), score, raw, int(card.get("ord", i) or 0)),
        )
        ids.append(int(cur.lastrowid))
    return ids


def add_repo_cards(search_id: int, cards: list[dict]) -> list[int]:
    """Bulk-insert the explained/ranked repo cards for a search. Returns new ids."""
    return run_in_tx(lambda c: _insert_repo_cards(c, search_id, cards))


def replace_repo_cards(search_id: int, cards: list[dict]) -> list[int]:
    """Atomically clear + re-insert a search's cards in ONE transaction.

    Delete-before-reinsert as a single tx closes the interleave window where a
    concurrent (or re-run) pass could duplicate cards or wipe freshly-written
    ones — the explainer uses this instead of separate delete + add calls.
    """
    def _do(c: sqlite3.Connection) -> list[int]:
        c.execute("DELETE FROM repo_cards WHERE search_id=?", (search_id,))
        return _insert_repo_cards(c, search_id, cards)

    return run_in_tx(_do)


# --------------------------------------------------------------------------- #
# Repo star snapshots (Tier-2 momentum / star-velocity)
# --------------------------------------------------------------------------- #

def add_star_snapshot(full_name: str, stars: int, forks: int = 0) -> int:
    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "INSERT INTO repo_star_snapshots(full_name, stars, forks) VALUES(?,?,?)",
            (full_name, int(stars or 0), int(forks or 0)),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def latest_snapshot(full_name: str) -> Optional[dict]:
    return _row(get_conn().execute(
        "SELECT * FROM repo_star_snapshots WHERE full_name=? ORDER BY captured_at DESC, id DESC LIMIT 1",
        (full_name,),
    ).fetchone())


def snapshots_since(full_name: str, iso_cutoff: str) -> list[dict]:
    """All snapshots for a repo captured at/after ``iso_cutoff`` (oldest first)."""
    return _rows(get_conn().execute(
        "SELECT * FROM repo_star_snapshots WHERE full_name=? AND captured_at >= ? "
        "ORDER BY captured_at ASC, id ASC",
        (full_name, iso_cutoff),
    ).fetchall())


# --------------------------------------------------------------------------- #
# Repo collections (MVP extra)
# --------------------------------------------------------------------------- #

def create_collection(name: str) -> int:
    with tx() as c:
        cur = c.execute("INSERT INTO repo_collections(name) VALUES(?)", (name,))
        return int(cur.lastrowid)


def list_collections() -> list[dict]:
    """Collections newest-first, each with an ``item_count`` aggregate."""
    return _rows(get_conn().execute(
        """SELECT col.*, COUNT(it.id) AS item_count
             FROM repo_collections col
             LEFT JOIN repo_collection_items it ON it.collection_id = col.id
            GROUP BY col.id
            ORDER BY col.created_at DESC, col.id DESC"""
    ).fetchall())


def get_collection(collection_id: int) -> Optional[dict]:
    coll = _row(get_conn().execute(
        "SELECT * FROM repo_collections WHERE id=?", (collection_id,)
    ).fetchone())
    if coll is None:
        return None
    coll["items"] = _rows(get_conn().execute(
        "SELECT * FROM repo_collection_items WHERE collection_id=? ORDER BY added_at, id",
        (collection_id,),
    ).fetchall())
    return coll


def rename_collection(collection_id: int, name: str) -> None:
    with tx() as c:
        c.execute("UPDATE repo_collections SET name=? WHERE id=?", (name, collection_id))


def delete_collection(collection_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM repo_collections WHERE id=?", (collection_id,))  # items cascade


def add_collection_item(collection_id: int, full_name: str,
                        url: Optional[str] = None, note: Optional[str] = None) -> int:
    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "INSERT INTO repo_collection_items(collection_id, full_name, url, note) VALUES(?,?,?,?)",
            (collection_id, full_name, url, note),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def delete_collection_item(item_id: int) -> None:
    with tx() as c:
        c.execute("DELETE FROM repo_collection_items WHERE id=?", (item_id,))


# --------------------------------------------------------------------------- #
# Ask-this-repo history (per search + repo)
# --------------------------------------------------------------------------- #

def add_repo_ask(search_id: int, full_name: str, question: str, answer: str,
                 ref_ids: Optional[list[int]] = None, grounded: bool = True) -> int:
    refs_json = json.dumps(ref_ids, ensure_ascii=False) if ref_ids is not None else None

    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            "INSERT INTO repo_asks(search_id, full_name, question, answer, ref_ids, grounded) "
            "VALUES(?,?,?,?,?,?)",
            (search_id, full_name, question, answer, refs_json, 1 if grounded else 0),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def get_repo_asks(search_id: int, full_name: Optional[str] = None) -> list[dict]:
    """Q&A history for a search, oldest-first; optionally scoped to one repo."""
    if full_name is not None:
        return _rows(get_conn().execute(
            "SELECT * FROM repo_asks WHERE search_id=? AND full_name=? ORDER BY id",
            (search_id, full_name),
        ).fetchall())
    return _rows(get_conn().execute(
        "SELECT * FROM repo_asks WHERE search_id=? ORDER BY id", (search_id,)
    ).fetchall())


# --------------------------------------------------------------------------- #
# App settings (key-value JSON)
# --------------------------------------------------------------------------- #

def get_setting(key: str) -> Any:
    row = get_conn().execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["value"])
    except Exception:
        return None


def set_settings(values: dict[str, Any]) -> None:
    """Write several settings in ONE transaction (all of them or none)."""
    def _body(c) -> None:
        for key, value in values.items():
            c.execute(
                """INSERT INTO app_settings(key, value) VALUES(?,?)
                   ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
                (key, json.dumps(value, ensure_ascii=False)),
            )

    run_in_tx(_body)


def set_setting(key: str, value: Any) -> None:
    with tx() as c:
        c.execute(
            """INSERT INTO app_settings(key, value) VALUES(?,?)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value""",
            (key, json.dumps(value, ensure_ascii=False)),
        )


def delete_setting(key: str) -> None:
    """Remove a setting row entirely (used to truly wipe vault rows on reset)."""
    with tx() as c:
        c.execute("DELETE FROM app_settings WHERE key=?", (key,))
