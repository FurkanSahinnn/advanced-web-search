"""Sources, chunks and vectors on a real database file."""

from __future__ import annotations

import sqlite3

import pytest

from advanced_web_search.config import get_settings
from advanced_web_search.db import database, repositories
from advanced_web_search.embeddings import embedder
from advanced_web_search.retrieval import vector_store

DIM = get_settings().embed_dim


def make_run() -> int:
    pid = repositories.create_project("t", "q", "en")
    return repositories.create_run(pid)["id"]


def add_source(run_id: int, name: str, **fields) -> int:
    return repositories.upsert_source(run_id, {
        "canonical_id": f"url:{name}", "title": name.title(), "url": f"https://x.example/{name}",
        **fields,
    })


def vectors() -> list[tuple[int, int]]:
    rows = database.get_conn().execute("SELECT run_id, chunk_id FROM vec_chunks ORDER BY chunk_id")
    return [(r["run_id"], r["chunk_id"]) for r in rows]


def test_delete_run_queries_removes_one_round_only(fresh_env):
    run_id, other = make_run(), make_run()
    for r, research_round in ((run_id, 1), (run_id, 2), (other, 1)):
        repositories.add_run_query(r, None, research_round, f"q{research_round}", 3)
    repositories.delete_run_queries(run_id, 1)
    assert [q["round"] for q in repositories.get_run_queries(run_id)] == [2]
    assert [q["round"] for q in repositories.get_run_queries(other)] == [1]


def test_a_second_hit_completes_the_stored_source(fresh_env):
    run_id = make_run()
    sid = add_source(run_id, "a", abstract="short", venue="Nature")
    assert add_source(run_id, "a", abstract="a longer abstract", full_text="body",
                      venue="Other", pdf_url="https://x.example/a.pdf", authors=["A. B"]) == sid
    add_source(run_id, "a", abstract="tiny")
    row = repositories.get_source(sid)
    assert (row["abstract"], row["full_text"], row["venue"]) == ("a longer abstract", "body", "Nature")
    assert row["pdf_url"] and row["authors"] == '["A. B"]'
    hits = database.get_conn().execute(
        "SELECT rowid FROM sources_fts WHERE sources_fts MATCH 'longer'").fetchall()
    assert [h["rowid"] for h in hits] == [sid]


async def test_indexing_again_adds_nothing_until_the_text_grows(fresh_env, monkeypatch):
    embedded: list[str] = []
    real = embedder.embed_texts
    monkeypatch.setattr(embedder, "embed_texts", lambda t: embedded.extend(t) or real(t))
    run_id = make_run()
    sid = add_source(run_id, "wind", abstract="Wind turbines spin.", venue="Energy",
                     published_date="2024-05-01")
    assert await vector_store.index_sources(run_id, [{"id": sid}]) == 1
    before = vectors()
    await vector_store.index_sources(run_id, [{"id": sid}, {"id": sid}])
    assert vectors() == before and embedded == ["Wind (Energy, 2024)\nWind turbines spin."]

    add_source(run_id, "wind", full_text="Rotor blades. " * 200)
    count = await vector_store.index_sources(run_id, [{"id": sid}])
    assert count > 1 and len(vectors()) == count and not set(vectors()) & set(before)
    texts = [h["text"] for h in await vector_store.hybrid_search("rotor turbines", run_id)]
    # Shown without the metadata prefix, and the abstract is not lost to the full text.
    assert any(t.startswith("Wind turbines spin.") for t in texts)


async def test_missing_vectors_are_added_later(fresh_env, monkeypatch):
    run_id = make_run()
    sid = add_source(run_id, "a", abstract="Some text about tides.")
    with monkeypatch.context() as m:
        m.setattr(embedder, "embed_texts", lambda texts: [])  # no model yet
        await vector_store.index_sources(run_id, [{"id": sid}])
    assert vectors() == []
    assert await vector_store.hybrid_search("tides", run_id)  # found by words
    await vector_store.index_sources(run_id, [{"id": sid}])
    assert len(vectors()) == 1


async def test_search_is_scoped_to_run_and_sources(fresh_env):
    small, big = make_run(), make_run()
    for i in range(30):
        s = add_source(big, f"b{i}", abstract=f"Tides and moon {i}.")
        await vector_store.index_sources(big, [{"id": s}])
    one, two = (add_source(small, n, abstract=f"Tides {n}.") for n in ("one", "two"))
    await vector_store.index_sources(small, [{"id": one}, {"id": two}])
    query = embedder.embed_query("unrelated words")
    # The other run's nearer vectors must not use up the k nearest neighbours.
    assert len(vector_store._vector_search_sync(query, small, 2)) == 2
    assert {h["source_id"] for h in await vector_store.hybrid_search("tides", small)} == {one, two}
    only = await vector_store.hybrid_search("tides", small, source_ids=[two])
    assert {h["source_id"] for h in only} == {two}
    assert await vector_store.hybrid_search("tides", small, source_ids=[]) == []

    assert vector_store.delete_run_vectors([small]) == 2
    assert {r for r, _ in vectors()} == {big}
    assert vector_store.delete_run_vectors([]) == 0


@pytest.fixture
def old_database(fresh_env):
    """The database as an earlier version wrote it: no run_id in vec_chunks."""
    run_id = make_run()
    sid = add_source(run_id, "a", abstract="x")
    ids, _ = repositories.sync_chunks(sid, ["t1", "t2"], ["t1", "t2"])
    path = get_settings().db_path
    database._conn.close()
    database._conn = None

    import sqlite_vec

    conn = sqlite3.connect(path, isolation_level=None)
    conn.enable_load_extension(True)
    sqlite_vec.load(conn)
    conn.execute("DROP TABLE vec_chunks")
    conn.execute(f"CREATE VIRTUAL TABLE vec_chunks USING vec0(chunk_id INTEGER PRIMARY KEY, "
                 f"source_id INTEGER, embedding FLOAT[{DIM}])")
    for n, cid in enumerate([*ids, 9999]):  # the last one belongs to a deleted chunk
        conn.execute("INSERT INTO vec_chunks VALUES(?,?,?)",
                     (cid, sid, sqlite_vec.serialize_float32([float(n + 1)] + [0.5] * (DIM - 1))))
    conn.close()
    return run_id, ids


def test_old_vectors_are_migrated_in_place(old_database):
    run_id, ids = old_database
    database.init_db()
    assert database.vec_available()
    assert vectors() == [(run_id, cid) for cid in ids]
    assert vector_store._vector_search_sync([2.0] + [0.5] * (DIM - 1), run_id, 5)[0] == ids[1]
    names = {r["name"] for r in database.get_conn().execute("SELECT name FROM sqlite_master")}
    assert "vec_chunks_migration" not in names


def test_a_failed_migration_keeps_the_old_vectors(old_database, monkeypatch):
    run_id, ids = old_database
    with monkeypatch.context() as m:
        m.setattr(database, "_VEC_DDL", "CREATE VIRTUAL TABLE vec_chunks USING nonsense({dim})")
        database.init_db()
        assert not database.vec_available()  # words only, but it starts
    database._conn.close()
    database._conn = None
    database.init_db()
    assert vectors() == [(run_id, cid) for cid in ids]
