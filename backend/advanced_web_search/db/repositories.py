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
from typing import Any, Iterable, Optional

from ..sources import integrity
from .database import get_conn, run_in_tx, tx, vec_available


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


# A project is as far along as its latest run. Deriving it here means the two can
# never disagree.
_PROJECT_SELECT = """
    SELECT p.*, COALESCE(
        (SELECT r.status FROM runs r WHERE r.project_id=p.id ORDER BY r.id DESC LIMIT 1),
        p.status) AS run_status
    FROM projects p"""


def _project_row(r: sqlite3.Row) -> dict:
    row = dict(r)
    row["status"] = row.pop("run_status")
    return row


def get_project(project_id: int) -> Optional[dict]:
    row = get_conn().execute(f"{_PROJECT_SELECT} WHERE p.id=?", (project_id,)).fetchone()
    return _project_row(row) if row is not None else None


def list_projects(limit: int = 100) -> list[dict]:
    return [_project_row(r) for r in get_conn().execute(
        f"{_PROJECT_SELECT} ORDER BY p.created_at DESC, p.id DESC LIMIT ?", (limit,)
    ).fetchall()]


def set_project_status(project_id: int, status: str) -> None:
    with tx() as c:
        c.execute(
            "UPDATE projects SET status=?, updated_at=datetime('now') WHERE id=?",
            (status, project_id),
        )


def delete_project(project_id: int) -> None:
    """Delete a project with everything its runs produced.

    Relational rows cascade; checkpoints and vectors live in tables without
    foreign keys. Stop the project's runs first (``graph.runner.delete_project``).
    """
    runs = _rows(get_conn().execute(
        "SELECT id, thread_id FROM runs WHERE project_id=?", (project_id,)
    ).fetchall())
    delete_run_vectors([r["id"] for r in runs])
    delete_checkpoints([r["thread_id"] for r in runs])
    with tx() as c:
        c.execute("DELETE FROM projects WHERE id=?", (project_id,))


def delete_run_vectors(run_ids: list[int]) -> None:
    """Remove the runs' rows from the vector index (before their chunks go)."""
    if not run_ids or not vec_available():
        return
    from ..retrieval import vector_store  # it imports this module

    drop = getattr(vector_store, "delete_run_vectors", None)
    if drop is not None:
        drop(run_ids)
        return
    marks = ",".join("?" for _ in run_ids)
    ids = [(r["id"],) for r in get_conn().execute(
        f"SELECT c.id FROM chunks c JOIN sources s ON s.id=c.source_id WHERE s.run_id IN ({marks})",
        tuple(run_ids),
    ).fetchall()]
    with tx() as c:
        c.executemany("DELETE FROM vec_chunks WHERE chunk_id=?", ids)


# LangGraph's own tables; they exist once the first research run was started.
_CHECKPOINT_TABLES = ("checkpoints", "writes")


def _checkpoint_tables() -> list[str]:
    return [r["name"] for r in get_conn().execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)", _CHECKPOINT_TABLES
    ).fetchall()]


def delete_task_writes(thread_id: str, task_ids: list[str]) -> None:
    """Forget what these steps of a checkpointed graph have stored, so that they run again."""
    with tx() as c:
        c.executemany("DELETE FROM writes WHERE thread_id=? AND task_id=?",
                      [(thread_id, t) for t in task_ids])


def delete_checkpoints(thread_ids: list[str]) -> None:
    """Drop the saved graph states of runs that will not continue."""
    tables = _checkpoint_tables() if thread_ids else []
    if not tables:
        return

    def _do(c: sqlite3.Connection) -> None:
        for table in tables:
            c.executemany(f"DELETE FROM {table} WHERE thread_id=?", [(t,) for t in thread_ids])

    run_in_tx(_do)


def purge_checkpoints() -> None:
    """Drop the states of deleted and finished runs that earlier versions kept."""
    tables = _checkpoint_tables()
    if not tables:
        return

    def _do(c: sqlite3.Connection) -> None:
        for table in tables:
            c.execute(
                f"DELETE FROM {table} WHERE thread_id NOT IN "
                "(SELECT thread_id FROM runs WHERE status NOT IN ('done','cancelled'))"
            )

    run_in_tx(_do)


# --------------------------------------------------------------------------- #
# Runs
# --------------------------------------------------------------------------- #

def create_run(project_id: int, config: Optional[dict] = None) -> dict:
    """A run waiting to be started. ``config`` holds its own settings; without
    one the runner fills it from the current settings when the run starts."""
    thread_id = uuid.uuid4().hex
    cfg = json.dumps(config, ensure_ascii=False) if config is not None else None
    with tx() as c:
        cur = c.execute(
            "INSERT INTO runs(project_id, thread_id, status, config) VALUES(?,?, 'created', ?)",
            (project_id, thread_id, cfg),
        )
        run_id = int(cur.lastrowid)
    return {"id": run_id, "project_id": project_id, "thread_id": thread_id, "status": "created"}


def get_run(run_id: int) -> Optional[dict]:
    return _row(get_conn().execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone())


def list_library_runs(limit: int, offset: int) -> list[dict]:
    """The latest run of every project with its question, newest first."""
    return _rows(get_conn().execute(
        """SELECT r.id AS run_id, r.project_id, p.root_query AS question, r.status,
                  r.started_at, r.finished_at,
                  EXISTS(SELECT 1 FROM reports WHERE run_id=r.id) AS has_report
           FROM runs r JOIN projects p ON p.id=r.project_id
           WHERE r.id=(SELECT MAX(id) FROM runs WHERE project_id=p.id)
           ORDER BY r.id DESC LIMIT ? OFFSET ?""", (limit, offset),
    ).fetchall())


def run_progress(run_id: int) -> Optional[dict]:
    """How far a run is, from what it has stored so far."""
    row = _row(get_conn().execute(
        """SELECT r.id AS run_id, p.root_query AS question, r.status, r.pause_reason,
                  r.pause_message, r.resume_at, r.error,
                  (SELECT json_extract(payload,'$.node') FROM run_events
                   WHERE run_id=r.id AND type='node_started' ORDER BY seq DESC LIMIT 1) AS step,
                  (SELECT COALESCE(MAX(round), 0) FROM run_queries WHERE run_id=r.id) AS round,
                  (SELECT COUNT(*) FROM sources WHERE run_id=r.id) AS sources_found,
                  (SELECT COUNT(*) FROM sources s JOIN source_scores c ON c.source_id=s.id
                   WHERE s.run_id=r.id AND c.kept=1) AS sources_kept
           FROM runs r JOIN projects p ON p.id=r.project_id WHERE r.id=?""", (run_id,),
    ).fetchone())
    if row:
        row["report_languages"] = [r["language"] for r in get_reports(run_id)]
    return row


def finished_runs(depth: str, languages: int, limit: int) -> list[dict]:
    """The latest finished runs of this depth and number of report languages."""
    return _rows(get_conn().execute(
        """SELECT llm_calls, tokens_in, tokens_out, second_opinion FROM runs
           WHERE status='done' AND llm_calls > 0 AND json_valid(config)
             AND json_extract(config, '$.depth')=?
             AND json_array_length(config, '$.report_languages')=?
           ORDER BY id DESC LIMIT ?""", (depth, languages, limit),
    ).fetchall())


def get_run_by_thread(thread_id: str) -> Optional[dict]:
    return _row(get_conn().execute("SELECT * FROM runs WHERE thread_id=?", (thread_id,)).fetchone())


def latest_run_for_project(project_id: int) -> Optional[dict]:
    return _row(get_conn().execute(
        "SELECT * FROM runs WHERE project_id=? ORDER BY id DESC LIMIT 1", (project_id,)
    ).fetchone())


def set_run_status(run_id: int, status: str, error: Optional[str] = None) -> None:
    """Set the status, except that a cancelled run stays cancelled."""
    transition_run(run_id, status, error=error)


def transition_run(run_id: int, to: str, *, allowed: Iterable[str] = (),
                   error: Optional[str] = None, pause: Optional[dict] = None,
                   **columns: Optional[str]) -> bool:
    """Move a run to another state if it is in one of the ``allowed`` ones.

    Check and update are one statement, so of two concurrent requests only one
    wins. ``pause`` is a ``run_paused`` payload. ``columns`` may set ``config``
    and ``decision`` along with it. Returns whether the run was moved.
    """
    allowed = tuple(allowed)
    unknown = set(columns) - {"config", "decision"}
    if unknown:
        raise ValueError(f"unknown columns: {unknown}")
    pause = pause or {}
    sets = {
        "status": to, "error": error,
        "pause_reason": pause.get("reason"), "pause_message": pause.get("message"),
        "pause_provider": pause.get("provider"), "resume_at": pause.get("resume_at"),
        **columns,
    }
    finished = "datetime('now')" if to in ("done", "error", "cancelled") else "NULL"
    where = (f"status IN ({','.join('?' for _ in allowed)})" if allowed
             else "status<>'cancelled'")

    def _do(c: sqlite3.Connection) -> bool:
        cur = c.execute(
            f"UPDATE runs SET {', '.join(f'{k}=?' for k in sets)}, finished_at={finished} "
            f"WHERE id=? AND {where}",
            (*sets.values(), run_id, *allowed),
        )
        if cur.rowcount:
            c.execute(
                "UPDATE projects SET updated_at=datetime('now') "
                "WHERE id=(SELECT project_id FROM runs WHERE id=?)", (run_id,),
            )
        return bool(cur.rowcount)

    return run_in_tx(_do)


def set_run_config(run_id: int, config: dict) -> None:
    with tx() as c:
        c.execute("UPDATE runs SET config=? WHERE id=?",
                  (json.dumps(config, ensure_ascii=False), run_id))


def run_ids_with_status(statuses: Iterable[str], *, repo: bool = False) -> list[int]:
    statuses = tuple(statuses)
    table = "repo_searches" if repo else "runs"
    marks = ",".join("?" for _ in statuses)
    return [int(r["id"]) for r in get_conn().execute(
        f"SELECT id FROM {table} WHERE status IN ({marks}) ORDER BY id", statuses
    ).fetchall()]


def run_ids_of_project(project_id: int) -> list[int]:
    return [int(r["id"]) for r in get_conn().execute(
        "SELECT id FROM runs WHERE project_id=? ORDER BY id", (project_id,)
    ).fetchall()]


# --------------------------------------------------------------------------- #
# Run events (the log behind the SSE stream)
# --------------------------------------------------------------------------- #

# kind -> (table, id column). The names are constants, never user input.
_EVENT_TABLES = {"run": ("run_events", "run_id"), "repo": ("repo_events", "search_id")}
# How a pass over the graph ended. Continuing the run makes these obsolete.
_END_EVENTS = ("run_paused", "awaiting_approval", "error", "run_finished", "repo_finished")


def append_events(kind: str, owner_id: int, frames: list[dict]) -> int:
    """Store frames under the next sequence numbers; returns the last one.

    Also drops what the new frames make obsolete, in the same transaction: the
    numbers continue from the highest stored one, so that row may only go once
    a higher one exists.
    """
    table, col = _EVENT_TABLES[kind]

    def _do(c: sqlite3.Connection) -> int:
        seq = int(c.execute(
            f"SELECT COALESCE(MAX(seq),0) AS m FROM {table} WHERE {col}=?", (owner_id,)
        ).fetchone()["m"])
        for frame in frames:
            seq += 1
            _drop_obsolete_events(c, table, col, owner_id, frame)
            c.execute(
                f"INSERT INTO {table}({col}, seq, type, payload) VALUES(?,?,?,?)",
                (owner_id, seq, frame["type"],
                 json.dumps({**frame, "seq": seq}, ensure_ascii=False, default=str)),
            )
        return seq

    return run_in_tx(_do)


def _drop_obsolete_events(c: Any, table: str, col: str, owner_id: int, frame: dict) -> None:
    def drop(where: str, *params: Any) -> None:
        c.execute(f"DELETE FROM {table} WHERE {col}=? AND {where}", (owner_id, *params))

    data = frame.get("data") or {}
    goes_on = frame["type"] == "run_started" or data.get("status") == "queued"
    if goes_on and table == "repo_events":
        drop("1")  # a repo search has no saved state: running it again starts over
    elif goes_on:
        drop(f"type IN ({','.join('?' for _ in _END_EVENTS)})", *_END_EVENTS)
    elif frame["type"] == "report_reset":
        drop("type='token' AND json_extract(payload,'$.data.language') IS ?", data.get("language"))
    elif frame["type"] == "report":
        lang = (data.get("report") or {}).get("language")
        drop("type='token' AND json_extract(payload,'$.data.language') IS ?", lang)
        drop("type='report' AND json_extract(payload,'$.data.report.language') IS ?", lang)
    elif frame["type"] == "second_opinion_started":
        # On a finished run: its end is reported again afterwards, so that a client which
        # replays the events does not stop following before the second opinion is there.
        drop(f"type IN ({','.join('?' for _ in _END_EVENTS)})", *_END_EVENTS)
        drop("type IN ('second_opinion_started','claim_review','second_opinion_finished')")
    elif frame["type"] == "run_finished":
        drop("type='token'")
        # Every ranking pass scores all sources again; only the last one counts.
        drop(f"""type='source_scored' AND seq NOT IN (
                 SELECT MAX(seq) FROM {table} WHERE {col}=? AND type='source_scored'
                 GROUP BY json_extract(payload,'$.data.source_id'))""", owner_id)


def read_events(kind: str, owner_id: int, after: int = 0, limit: int = 500) -> list[dict]:
    """Events with a higher seq than ``after``: ``[{seq, type, payload}]``."""
    table, col = _EVENT_TABLES[kind]
    return _rows(get_conn().execute(
        f"SELECT seq, type, payload FROM {table} WHERE {col}=? AND seq>? ORDER BY seq LIMIT ?",
        (owner_id, after, limit),
    ).fetchall())


def last_event(kind: str, owner_id: int) -> Optional[dict]:
    table, col = _EVENT_TABLES[kind]
    return _row(get_conn().execute(
        f"SELECT seq, type, payload FROM {table} WHERE {col}=? ORDER BY seq DESC LIMIT 1", (owner_id,)
    ).fetchone())


def was_started(run_id: int) -> bool:
    """Whether the run has been worked on before (as far as the event log knows)."""
    return get_conn().execute(
        "SELECT 1 FROM run_events WHERE run_id=? AND type='run_started' LIMIT 1", (run_id,)
    ).fetchone() is not None


def unfinished_report_languages(run_id: int) -> list[str]:
    """Languages with streamed report text that never became a report."""
    return [r["lang"] for r in get_conn().execute(
        "SELECT DISTINCT json_extract(payload,'$.data.language') AS lang "
        "FROM run_events WHERE run_id=? AND type='token'", (run_id,)
    ).fetchall()]


# --------------------------------------------------------------------------- #
# Run cost
# --------------------------------------------------------------------------- #


def add_run_cost(run_id: int, cost: dict) -> None:
    """Add LLM token/cost usage to the run's totals (missing keys count as 0)."""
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
        # Not waiting for the checkpointer, for the reason given in tx().
        get_conn().without_waiting("PRAGMA wal_checkpoint(TRUNCATE)")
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


def keep_only_subtopics(project_id: int, ids: set[int]) -> None:
    """Delete the subtopics that are not in ``ids``.

    A gap analysis that was interrupted after adding follow-up questions runs
    again and adds them once more; the run's saved state knows which rows count.
    Does nothing when none of ``ids`` exists (the state is not about these rows).
    """
    def _do(c: sqlite3.Connection) -> None:
        present = {int(r["id"]) for r in c.execute(
            "SELECT id FROM subtopics WHERE project_id=?", (project_id,)).fetchall()}
        if present & ids:
            c.executemany("DELETE FROM subtopics WHERE id=?", [(i,) for i in present - ids])

    run_in_tx(_do)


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
    notices = cand.get("integrity")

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
            if notices:
                both = integrity.merge(json.loads(existing["integrity"] or "null"), notices)
                changes["integrity"] = json.dumps(both)
            if json.loads(existing["authors"] or "[]") == [] and cand.get("authors"):
                changes["authors"] = authors
            if changes:
                sets = ", ".join(f"{k}=?" for k in changes)
                c.execute(f"UPDATE sources SET {sets} WHERE id=?", (*changes.values(), existing["id"]))
            return int(existing["id"])
        cur = c.execute(
            """INSERT INTO sources(run_id, subtopic_id, canonical_id, kind, provider, title,
               authors, venue, published_date, url, pdf_url, abstract, full_text,
               cited_by_count, is_oa, raw, integrity)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (run_id, cand.get("subtopic_id"), cand["canonical_id"], cand.get("kind", "web"),
             cand.get("provider"), cand.get("title"), authors, cand.get("venue"),
             cand.get("published_date"), cand.get("url"), cand.get("pdf_url"),
             cand.get("abstract"), cand.get("full_text"), cand.get("cited_by_count"),
             1 if cand.get("is_oa") else 0, raw, json.dumps(notices) if notices else None),
        )
        return int(cur.lastrowid)

    return run_in_tx(_do)


def set_source_integrity(records: dict[int, dict]) -> None:
    """{source id: integrity record}"""
    with tx() as c:
        c.executemany("UPDATE sources SET integrity=? WHERE id=?",
                      [(json.dumps(rec), sid) for sid, rec in records.items()])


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
    """The claims of a run, each with its ``citations`` and ``reviews``."""
    claims = _rows(get_conn().execute(
        "SELECT * FROM claims WHERE run_id=? ORDER BY id", (run_id,)
    ).fetchall())
    reviews: dict[int, list[dict]] = {}
    for r in _rows(get_conn().execute(
        "SELECT v.* FROM claim_reviews v JOIN claims c ON c.id=v.claim_id WHERE c.run_id=? "
        "ORDER BY v.id", (run_id,),
    ).fetchall()):
        reviews.setdefault(r["claim_id"], []).append(r)
    for cl in claims:
        cl["citations"] = _rows(get_conn().execute(
            "SELECT * FROM citations WHERE claim_id=?", (cl["id"],)
        ).fetchall())
        cl["reviews"] = reviews.get(cl["id"], [])
    return claims


# --------------------------------------------------------------------------- #
# Second opinions
# --------------------------------------------------------------------------- #

def begin_second_opinion(run_id: int, summary: dict) -> bool:
    """Claim the run for a second opinion; False when it is not finished or has one running."""
    with tx() as c:
        return bool(c.execute(
            "UPDATE runs SET second_opinion=? WHERE id=? AND status='done' AND "
            "COALESCE(json_extract(second_opinion,'$.status'),'')<>'running'",
            (json.dumps(summary, ensure_ascii=False), run_id),
        ).rowcount)


def set_second_opinion(run_id: int, summary: dict) -> None:
    with tx() as c:
        c.execute("UPDATE runs SET second_opinion=? WHERE id=?",
                  (json.dumps(summary, ensure_ascii=False), run_id))


def fail_second_opinion(run_id: Optional[int], error: str) -> None:
    """End a second opinion that nobody is working on any more; None = of all runs."""
    with tx() as c:
        c.execute(
            "UPDATE runs SET second_opinion=json_set(second_opinion,'$.status','error','$.error',?) "
            "WHERE json_extract(second_opinion,'$.status')='running' AND id=COALESCE(?, id)",
            (error, run_id),
        )


def save_claim_review(claim_id: int, model: str, verdict: str, rationale: str) -> None:
    """Store a model's verdict on a claim, replacing its earlier one."""
    def _do(c: sqlite3.Connection) -> None:
        c.execute("DELETE FROM claim_reviews WHERE claim_id=? AND model=?", (claim_id, model))
        c.execute("INSERT INTO claim_reviews(claim_id, model, verdict, rationale) VALUES(?,?,?,?)",
                  (claim_id, model, verdict, rationale))

    run_in_tx(_do)


def save_report(run_id: int, markdown: str, *, language: str = "en", ord: int = 0,
                consensus_summary: str = "", disagreements: Optional[str] = None,
                comprehensiveness: float = 0.0,
                certainty: float = 0.0, ref_ids: Optional[list[int]] = None) -> int:
    # `ref_ids` is the [n]->source-id mapping (n == index+1) persisted as JSON so
    # clients/exports can resolve inline citation markers exactly. None for older
    # callers/runs that didn't compute it. `disagreements` is the conflict
    # counterpart to `consensus_summary` (both free text, may be empty).
    # Replaces the run's previous report in that language.
    refs_json = json.dumps(ref_ids, ensure_ascii=False) if ref_ids is not None else None

    def _do(c: sqlite3.Connection) -> int:
        c.execute("DELETE FROM reports WHERE run_id=? AND language=?", (run_id, language))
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
        # The same query in the same round means the step was repeated.
        seen = c.execute(
            "SELECT id FROM run_queries WHERE run_id=? AND subtopic_id IS ? AND round=? AND query=?",
            (run_id, subtopic_id, int(research_round), query),
        ).fetchone()
        if seen:
            c.execute("UPDATE run_queries SET hits=? WHERE id=?", (int(hits), seen["id"]))
            return int(seen["id"])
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
                       ui_language: str = "tr", config: Optional[dict] = None) -> int:
    filters_json = json.dumps(filters, ensure_ascii=False) if filters is not None else None
    config_json = json.dumps(config, ensure_ascii=False) if config is not None else None

    def _do(c: sqlite3.Connection) -> int:
        cur = c.execute(
            """INSERT INTO repo_searches(mode, query, intent, filters, ui_language, status, config)
               VALUES(?,?,?,?,?, 'created', ?)""",
            (mode, query, intent, filters_json, ui_language, config_json),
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
    """Set the status, except that a cancelled search stays cancelled."""
    transition_repo_search(search_id, status, error=error)


def transition_repo_search(search_id: int, to: str, *, allowed: Iterable[str] = (),
                           error: Optional[str] = None, config: Optional[str] = None) -> bool:
    """Move a search to another state if it is in an ``allowed`` one (see transition_run)."""
    allowed = tuple(allowed)
    where = (f"status IN ({','.join('?' for _ in allowed)})" if allowed
             else "status<>'cancelled'")
    return run_in_tx(lambda c: bool(c.execute(
        f"UPDATE repo_searches SET status=?, error=?, config=COALESCE(?, config) WHERE id=? AND {where}",
        (to, error, config, search_id, *allowed),
    ).rowcount))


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
    """Add LLM token/cost usage to the search's totals."""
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
            delete_project(project_id)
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
