"""
Hybrid retrieval over indexed source chunks.

Indexing builds chunks per source (title, venue and year + body), persists them via the
repositories layer (which also populates `chunks_fts` through triggers), and —
when sqlite-vec is available — embeds each chunk and writes a row into the
`vec_chunks` vec0 virtual table.

Search fuses two retrievers with Reciprocal Rank Fusion (RRF):
    * VECTOR  : KNN over `vec_chunks` (sqlite-vec MATCH), scoped to the run.
    * LEXICAL : BM25 over `chunks_fts`, scoped to the run.

If sqlite-vec is unavailable we degrade to lexical-only. Every public call is
defensive: on error we log and return a safe value (0 indexed / [] results).
All synchronous SQLite work runs in a worker thread.
"""

from __future__ import annotations

import asyncio
import logging
import re

from ..config import get_settings
from ..db import database as db
from ..db import repositories
from ..embeddings import embedder
from ..utils.text import chunk_text, join_texts

log = logging.getLogger("advanced_web_search.vector_store")

# Keep alphanumerics / unicode word chars; everything else becomes a separator.
_FTS_TOKEN = re.compile(r"[^\w]+", re.UNICODE)


def _sanitize_fts(query: str, *, max_terms: int = 32) -> str:
    """Turn an arbitrary query into a safe FTS5 MATCH string.

    Strips quotes/parens/operators by keeping only word tokens, then joins them
    with OR. Returns "" when nothing usable remains (caller should skip lexical).
    """
    if not query:
        return ""
    tokens = [t for t in _FTS_TOKEN.split(query) if t]
    # drop pure-noise single chars, cap term count
    tokens = [t for t in tokens if len(t) >= 2][:max_terms]
    if not tokens:
        # fall back to any single tokens if the >=2 filter emptied it
        tokens = [t for t in _FTS_TOKEN.split(query) if t][:max_terms]
    if not tokens:
        return ""
    # quote each term to neutralize any residual FTS syntax, join with OR
    return " OR ".join(f'"{t}"' for t in tokens)


# --------------------------------------------------------------------------- #
# Indexing
# --------------------------------------------------------------------------- #

_EMBED_BATCH = 64


def _serializer():
    """sqlite-vec's float32 serializer, or None when vectors cannot be stored."""
    if not db.vec_available():
        return None
    try:
        import sqlite_vec

        return sqlite_vec.serialize_float32
    except Exception as exc:
        log.warning("sqlite_vec serialize unavailable; indexing lexical-only: %s", exc)
        return None


def metadata_prefix(src: dict) -> str:
    """What a chunk is part of. Later chunks of a text rarely name it themselves,
    so this goes in front of every chunk that is embedded and FTS-indexed."""
    year = str(src.get("published_date") or "")[:4]
    where = ", ".join(p for p in ((src.get("venue") or "").strip(), year) if p)
    title = (src.get("title") or "").strip()
    return f"{title} ({where})" if title and where else title or where


def _index_sources_sync(run_id: int, source_ids: list[int]) -> int:
    total = 0
    pending: list[tuple[int, int, str]] = []  # (chunk_id, source_id, text) without a vector
    serialize = _serializer()
    for source_id in dict.fromkeys(source_ids):
        try:
            # The stored row, not the caller's copy: it has the best text of all hits.
            src = repositories.get_source(source_id)
            if not src:
                continue
            chunks = chunk_text(join_texts(src.get("abstract"), src.get("full_text")))
            prefix = metadata_prefix(src)
            if not chunks and prefix:
                chunks = [prefix]  # findable by title, though it proves nothing
                texts = chunks
            else:
                texts = [f"{prefix}\n{ch}".strip() for ch in chunks]
            if not texts:
                continue
            ids, removed = repositories.sync_chunks(source_id, texts, chunks)
            total += len(ids)
            if serialize is None:
                continue
            if removed:
                _delete_vectors("chunk_id", removed)
            present = _present_vectors(ids)
            pending += [(cid, source_id, t) for cid, t in zip(ids, texts) if cid not in present]
        except Exception as exc:
            log.warning("indexing source %s failed: %s", source_id, exc)

    # Vector rows are best-effort: the chunks are searchable by words already.
    for start in range(0, len(pending), _EMBED_BATCH):
        batch = pending[start:start + _EMBED_BATCH]
        try:
            vectors = embedder.embed_texts([t for _, _, t in batch])
            if len(vectors or []) != len(batch):
                break  # no usable model; the next batch would not fare better
            _store_vectors(run_id, [(c, s, serialize(v)) for (c, s, _), v in zip(batch, vectors)])
        except Exception as exc:
            log.warning("vector indexing failed: %s", exc)
            break
    return total


def _present_vectors(chunk_ids: list[int]) -> set[int]:
    marks = ",".join("?" for _ in chunk_ids)
    rows = db.get_conn().execute(
        f"SELECT chunk_id FROM vec_chunks WHERE chunk_id IN ({marks})", tuple(chunk_ids)
    )
    return {int(r["chunk_id"]) for r in rows}


def _store_vectors(run_id: int, rows: list[tuple[int, int, bytes]]) -> None:
    def _do(conn) -> None:
        for cid, sid, blob in rows:
            # Another sub-question may have re-indexed the source in the meantime.
            if not conn.execute("SELECT 1 FROM chunks WHERE id=?", (cid,)).fetchone():
                continue
            conn.execute("DELETE FROM vec_chunks WHERE chunk_id=?", (cid,))
            conn.execute(
                "INSERT INTO vec_chunks(run_id, chunk_id, source_id, embedding) VALUES(?,?,?,?)",
                (run_id, cid, sid, blob),
            )

    db.run_in_tx(_do)


def _delete_vectors(column: str, ids: list[int]) -> int:
    def _do(conn) -> int:
        return sum(
            conn.execute(f"DELETE FROM vec_chunks WHERE {column}=?", (int(i),)).rowcount
            for i in ids
        )

    return db.run_in_tx(_do)


def delete_run_vectors(run_ids: list[int]) -> int:
    """Remove the vectors of deleted runs. Returns how many there were.

    ``vec_chunks`` is a virtual table, so ON DELETE CASCADE does not reach it.
    """
    if not run_ids or not db.vec_available():
        return 0
    return _delete_vectors("run_id", run_ids)


async def index_sources(run_id: int, sources: list[dict]) -> int:
    """Chunk and index stored sources (dicts with an ``id``). Returns the chunk count.

    Safe to repeat: unchanged chunks are kept, missing vectors are added, and a source
    whose text has grown is re-chunked.
    """
    ids = [int(s["id"]) for s in sources or [] if s.get("id") is not None]
    try:
        return await asyncio.to_thread(_index_sources_sync, run_id, ids)
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("index_sources failed: %s", exc)
        return 0


# --------------------------------------------------------------------------- #
# Search
# --------------------------------------------------------------------------- #

def _vector_search_sync(
    qvec: list[float], run_id: int, k: int, source_ids: list[int] | None = None
) -> list[int]:
    """Return chunk_ids ranked best->worst from the vec KNN, scoped to run_id."""
    serialize = _serializer()
    if serialize is None:
        return []
    sql = "SELECT chunk_id FROM vec_chunks WHERE run_id = ? AND embedding MATCH ? AND k = ?"
    params: list = [run_id, serialize([float(x) for x in qvec]), int(k)]
    if source_ids is not None:
        sql += f" AND source_id IN ({','.join('?' for _ in source_ids)})"
        params += source_ids
    try:
        rows = db.get_conn().execute(sql + " ORDER BY distance", tuple(params)).fetchall()
    except Exception as exc:
        log.warning("vector KNN failed: %s", exc)
        return []
    return [int(r["chunk_id"]) for r in rows]


def _lexical_search_sync(
    match: str, run_id: int, limit: int, source_ids: list[int] | None = None
) -> list[int]:
    """Return chunk_ids ranked best->worst from BM25, scoped to run_id."""
    if not match:
        return []
    params: list = [match, run_id]
    scope = ""
    if source_ids is not None:
        scope = f"AND s.id IN ({','.join('?' for _ in source_ids)}) "
        params += source_ids
    try:
        conn = db.get_conn()
        rows = conn.execute(
            "SELECT c.id AS chunk_id, c.source_id AS source_id, bm25(chunks_fts) AS rank "
            "FROM chunks_fts JOIN chunks c ON c.id = chunks_fts.rowid "
            "JOIN sources s ON s.id = c.source_id "
            f"WHERE chunks_fts MATCH ? AND s.run_id = ? {scope}ORDER BY rank LIMIT ?",
            (*params, int(limit)),
        ).fetchall()
    except Exception as exc:
        log.warning("lexical search failed: %s", exc)
        return []
    # bm25 lower = better, query already ORDER BY rank ASC
    return [int(r["chunk_id"]) for r in rows]


def _fetch_chunk_rows(chunk_ids: list[int]) -> dict[int, dict]:
    """Map chunk_id -> {text, source_id} for the given ids."""
    if not chunk_ids:
        return {}
    try:
        conn = db.get_conn()
        placeholders = ",".join("?" for _ in chunk_ids)
        # Return the RAW (un-contextualized) chunk for display; falls back to the
        # indexed `text` when no separate raw_text was stored (contextual
        # retrieval off / older rows).
        rows = conn.execute(
            f"SELECT id, source_id, COALESCE(raw_text, text) AS text "
            f"FROM chunks WHERE id IN ({placeholders})",
            tuple(int(c) for c in chunk_ids),
        ).fetchall()
        return {int(r["id"]): {"text": r["text"], "source_id": int(r["source_id"])} for r in rows}
    except Exception as exc:
        log.warning("chunk fetch failed: %s", exc)
        return {}


def _rrf_fuse(rankings: list[list[int]], k: int) -> dict[int, float]:
    """Reciprocal Rank Fusion over multiple ranked id lists. id -> fused score."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, cid in enumerate(ranking):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return scores


def _hybrid_search_sync(
    query: str, run_id: int, top_k: int, qvec: list[float],
    source_ids: list[int] | None = None,
) -> list[dict]:
    try:
        settings = get_settings()
        rrf_k = int(settings.rrf_k)
    except Exception:
        rrf_k = 60

    rankings: list[list[int]] = []

    # (a) vector
    vec_ok = False
    try:
        vec_ok = db.vec_available()
    except Exception:
        vec_ok = False
    if vec_ok and qvec:
        vec_ranking = _vector_search_sync(qvec, run_id, top_k * 5, source_ids)
        if vec_ranking:
            rankings.append(vec_ranking)

    # (b) lexical
    match = _sanitize_fts(query)
    lex_ranking = _lexical_search_sync(match, run_id, top_k * 5, source_ids)
    if lex_ranking:
        rankings.append(lex_ranking)

    if not rankings:
        return []

    fused = _rrf_fuse(rankings, rrf_k)
    if not fused:
        return []

    top_ids = sorted(fused, key=lambda c: fused[c], reverse=True)[:top_k]
    chunk_map = _fetch_chunk_rows(top_ids)

    out: list[dict] = []
    for cid in top_ids:
        row = chunk_map.get(cid)
        if not row:
            continue
        out.append({
            "chunk_id": cid,
            "source_id": row["source_id"],
            "text": row["text"],
            "score": float(fused[cid]),
        })
    return out


async def hybrid_search(
    query: str, run_id: int, top_k: int = 12, source_ids: list[int] | None = None
) -> list[dict]:
    """RRF-fuse vector + lexical retrieval. Returns [{chunk_id, source_id, text, score}].

    ``source_ids`` limits the search to these sources; None means the whole run.
    """
    if source_ids is not None and not source_ids:
        return []
    try:
        qvec: list[float] = []
        try:
            if db.vec_available():
                qvec = await embedder.aembed_query(query)
        except Exception as exc:
            log.warning("query embedding failed; lexical-only: %s", exc)
            qvec = []
        return await asyncio.to_thread(_hybrid_search_sync, query, run_id, top_k, qvec, source_ids)
    except Exception as exc:  # pragma: no cover - defensive
        log.warning("hybrid_search failed: %s", exc)
        return []
