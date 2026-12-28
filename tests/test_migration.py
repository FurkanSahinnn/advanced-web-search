"""Opening a database that was written before runs worked in the background."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from advanced_web_search.config import get_settings
from advanced_web_search.db import database, repositories
from advanced_web_search.graph import runner
from advanced_web_search.graph.repo import runner as repo_runner

OLD_SCHEMA = Path(__file__).with_name("old_schema.sql")
DECISION = {"approved_subtopics": [{"id": 1, "question": "q", "keep": True}]}


@pytest.fixture
def old_db(fresh_env):
    """The data directory of an existing installation, with the app closed."""
    database.get_conn().close()
    database._conn = None
    path = get_settings().db_path
    for suffix in ("", "-wal", "-shm"):
        Path(f"{path}{suffix}").unlink(missing_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(OLD_SCHEMA.read_text(encoding="utf-8"))
    conn.executescript(database._FTS_DDL)
    rows = [
        # project status, run status, thread
        ("done", "done", "t-done"),
        ("running", "running", "t-running"),
        ("awaiting_approval", "awaiting_approval", "t-waiting"),
        ("running", "cancelled", "t-cancelled"),
        ("running", "error", "t-error"),
    ]
    for i, (project, run, thread) in enumerate(rows, 1):
        conn.execute("INSERT INTO projects(id, title, root_query, status) VALUES(?,?,?,?)",
                     (i, f"P{i}", f"Question {i}?", project))
        conn.execute("INSERT INTO runs(id, project_id, thread_id, status, error) VALUES(?,?,?,?,?)",
                     (i, i, thread, run, "It broke." if run == "error" else None))
    conn.execute("INSERT INTO sources(id, run_id, canonical_id, title) VALUES(1, 1, 'url:a', 'Kept')")
    conn.execute("INSERT INTO chunks(id, source_id, ordinal, text) VALUES(1, 1, 0, 'findable words')")
    conn.execute("INSERT INTO reports(run_id, markdown, language) VALUES(1, '# Kept', 'en')")
    conn.execute("INSERT INTO repo_searches(id, mode, query, status) VALUES(1, 'search', 'x', 'running')")
    conn.execute("INSERT INTO repo_searches(id, mode, query, status) VALUES(2, 'search', 'y', 'done')")
    settings = {
        "depth": "deep", "pending_approval:2": DECISION, "pending_approval:1": None,
        "cancel:4": True, "repo_cancel:1": True, "cancelled_colour": "kept",
    }
    conn.executemany("INSERT INTO app_settings(key, value) VALUES(?,?)",
                     [(k, json.dumps(v)) for k, v in settings.items()])
    conn.execute("CREATE TABLE checkpoints(thread_id TEXT, checkpoint_id TEXT)")
    conn.execute("CREATE TABLE writes(thread_id TEXT, checkpoint_id TEXT)")
    for thread in [r[2] for r in rows] + ["t-deleted-long-ago"]:
        conn.execute("INSERT INTO checkpoints VALUES(?, 'c')", (thread,))
        conn.execute("INSERT INTO writes VALUES(?, 'c')", (thread,))
    conn.commit()
    conn.close()


async def _open():
    database.init_db()
    await runner.recover()
    await repo_runner.recover()


async def test_an_old_database_keeps_its_data(old_db):
    await _open()
    assert [p["title"] for p in repositories.list_projects()] == ["P5", "P4", "P3", "P2", "P1"]
    assert repositories.get_report(1)["markdown"] == "# Kept"
    assert [(s["title"], s["integrity"]) for s in repositories.get_sources(1)] == [("Kept", None)]
    assert repositories.get_run(1)["second_opinion"] is None
    conn = database.get_conn()
    assert conn.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH 'findable'").fetchone()[0] == 1
    # The per-run flags left the settings; the real settings stayed.
    assert repositories.get_setting("depth") == "deep"
    keys = {r["key"] for r in conn.execute("SELECT key FROM app_settings").fetchall()}
    assert keys == {"depth", "cancelled_colour"}
    assert json.loads(repositories.get_run(2)["decision"]) == DECISION
    assert repositories.get_run(1)["decision"] is None


async def test_runs_of_an_old_database_get_a_true_status(old_db):
    await _open()
    assert {i: repositories.get_run(i)["status"] for i in range(1, 6)} == {
        1: "done", 2: "paused", 3: "awaiting_approval", 4: "cancelled", 5: "error"}
    # Projects used to be stuck in "running".
    assert {p["id"]: p["status"] for p in repositories.list_projects()} == {
        1: "done", 2: "paused", 3: "awaiting_approval", 4: "cancelled", 5: "error"}
    assert repositories.get_repo_search(1)["status"] == "error"
    assert repositories.get_repo_search(2)["status"] == "done"
    left = {r[0] for r in database.get_conn().execute("SELECT thread_id FROM checkpoints").fetchall()}
    assert left == {"t-running", "t-waiting", "t-error"}


def _content():
    conn = database.get_conn()
    tables = ("projects", "runs", "sources", "chunks", "reports", "app_settings", "repo_searches",
              "run_events", "repo_events", "checkpoints", "writes")
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t}").fetchall()] for t in tables}


async def test_opening_it_again_changes_nothing(old_db):
    await _open()
    first = _content()
    database.get_conn().close()
    database._conn = None
    await _open()
    assert _content() == first


def test_two_processes_do_not_migrate_at_the_same_time(old_db, monkeypatch):
    # Between "is the column there?" and adding it, the other process must have to wait.
    real, refused = database._column_names, []

    def _column_names(conn, table):
        names = real(conn, table)
        other = sqlite3.connect(get_settings().db_path, timeout=0)
        try:
            other.execute("ALTER TABLE runs ADD COLUMN config TEXT")
        except sqlite3.OperationalError as exc:
            refused.append(str(exc))
        finally:
            other.close()
        return names

    monkeypatch.setattr(database, "_column_names", _column_names)
    database.init_db()
    assert set(refused) == {"database is locked"}
