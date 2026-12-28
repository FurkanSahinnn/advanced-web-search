-- =====================================================================
-- Advanced Web Search relational schema (SQLite, WAL mode).
-- Plain tables + indexes only. The vector (vec0) and full-text (fts5)
-- virtual tables are created at runtime by retrieval/vector_store.py
-- AFTER the sqlite-vec extension is loaded. LangGraph checkpoint tables
-- are created and owned by langgraph-checkpoint-sqlite.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- Top-level research project: one root question.
CREATE TABLE IF NOT EXISTS projects (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    title            TEXT    NOT NULL,
    root_query       TEXT    NOT NULL,
    language         TEXT    NOT NULL DEFAULT 'auto',   -- 'auto' | 'tr' | 'en' | ... (search hint)
    report_languages TEXT,                              -- JSON array of report output langs (nullable)
    status           TEXT    NOT NULL DEFAULT 'created', -- only used while a project has no run; readers get the latest run's status
    created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at       TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Nested sub-question decomposition tree (parent_id => self-reference).
CREATE TABLE IF NOT EXISTS subtopics (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id  INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    parent_id   INTEGER REFERENCES subtopics(id) ON DELETE CASCADE,
    question    TEXT    NOT NULL,
    perspective TEXT,                              -- STORM-style angle/persona
    rationale   TEXT,
    depth       INTEGER NOT NULL DEFAULT 0,
    ord         INTEGER NOT NULL DEFAULT 0,
    approved    INTEGER NOT NULL DEFAULT 0,        -- 0/1, set by HITL gate
    status      TEXT    NOT NULL DEFAULT 'pending' -- pending|researching|done
);
CREATE INDEX IF NOT EXISTS ix_subtopics_project ON subtopics(project_id);
CREATE INDEX IF NOT EXISTS ix_subtopics_parent  ON subtopics(parent_id);

-- One execution of the research graph for a project.
CREATE TABLE IF NOT EXISTS runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id     INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    thread_id      TEXT    NOT NULL,               -- LangGraph checkpoint thread id
    status         TEXT    NOT NULL DEFAULT 'created', -- created|running|awaiting_approval|paused|done|error|cancelled
    error          TEXT,
    started_at     TEXT    NOT NULL DEFAULT (datetime('now')),
    finished_at    TEXT,
    config         TEXT,                           -- JSON: this run's own settings (depth, weights, scope, ...)
    decision       TEXT,                           -- JSON: the ApprovalDecision, once given
    pause_reason   TEXT,                           -- auth|rate_limit|not_installed|unavailable|interrupted
    pause_message  TEXT,
    pause_provider TEXT,
    resume_at      TEXT,                           -- ISO UTC: when a usage limit resets
    second_opinion TEXT                            -- JSON: the latest second opinion (model, status, counts)
);
CREATE INDEX IF NOT EXISTS ix_runs_project ON runs(project_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_runs_thread ON runs(thread_id);

-- Deduplicated retrieved sources (canonical_id = DOI / arXiv-id / normalized URL).
CREATE TABLE IF NOT EXISTS sources (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id         INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    subtopic_id    INTEGER REFERENCES subtopics(id) ON DELETE SET NULL,
    canonical_id   TEXT    NOT NULL,               -- doi:.. | arxiv:.. | url:..
    kind           TEXT    NOT NULL DEFAULT 'web', -- web|academic|preprint|dataset|code
    provider       TEXT,                           -- arxiv|crossref|openalex|duckduckgo|...
    title          TEXT,
    authors        TEXT,                            -- JSON array string
    venue          TEXT,
    published_date TEXT,
    url            TEXT,
    pdf_url        TEXT,
    abstract       TEXT,
    full_text      TEXT,
    cited_by_count INTEGER,
    is_oa          INTEGER NOT NULL DEFAULT 0,
    raw            TEXT,                            -- JSON of provider payload
    integrity      TEXT,                            -- JSON: retracted|corrected|concern, notice, whether it was checked
    fetched_at     TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_sources_run ON sources(run_id);
CREATE INDEX IF NOT EXISTS ix_sources_subtopic ON sources(subtopic_id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_sources_run_canonical ON sources(run_id, canonical_id);

-- Transparent multi-signal scoring, one row per source.
CREATE TABLE IF NOT EXISTS source_scores (
    source_id        INTEGER PRIMARY KEY REFERENCES sources(id) ON DELETE CASCADE,
    relevance        REAL NOT NULL DEFAULT 0,
    authority        REAL NOT NULL DEFAULT 0,
    recency          REAL NOT NULL DEFAULT 0,
    citation_impact  REAL NOT NULL DEFAULT 0,
    evidence         REAL NOT NULL DEFAULT 0,
    final_score      REAL NOT NULL DEFAULT 0,
    match_score      INTEGER NOT NULL DEFAULT 0,   -- 0-100 intuitive headline score
    evidence_type    TEXT,                          -- meta_analysis|rct|peer_reviewed|preprint|news|blog
    kept             INTEGER NOT NULL DEFAULT 1,
    why_kept         TEXT,                          -- one-line rationale chip
    breakdown        TEXT                           -- JSON: per-criterion detail + supporting quote
);

-- Chunked source text (for embeddings + chunk-level lexical search).
CREATE TABLE IF NOT EXISTS chunks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id   INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    ordinal     INTEGER NOT NULL DEFAULT 0,
    text        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_chunks_source ON chunks(source_id);

-- Synthesized assertions made in the report.
CREATE TABLE IF NOT EXISTS claims (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id       INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    subtopic_id  INTEGER REFERENCES subtopics(id) ON DELETE SET NULL,
    text         TEXT NOT NULL,
    status       TEXT NOT NULL DEFAULT 'supported'  -- supported|unsupported|removed
);
CREATE INDEX IF NOT EXISTS ix_claims_run ON claims(run_id);

-- Claim -> source links, annotated by the adversarial Verifier.
CREATE TABLE IF NOT EXISTS citations (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id         INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    source_id        INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
    stance           TEXT NOT NULL DEFAULT 'supporting', -- supporting|contrasting|mentioning
    supporting_quote TEXT,
    verified         INTEGER NOT NULL DEFAULT 0,         -- link liveness (NOT entailment)
    dead_link        INTEGER NOT NULL DEFAULT 0,
    support          TEXT,                               -- supported|partial|unsupported|unverifiable
    support_score    REAL                                -- 0-1 claim<->source similarity (prefilter)
);
CREATE INDEX IF NOT EXISTS ix_citations_claim ON citations(claim_id);

-- What another model (a "second opinion") says about a claim. The Verifier's own
-- verdict stays on the citations; this never replaces it.
CREATE TABLE IF NOT EXISTS claim_reviews (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id     INTEGER NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
    model        TEXT NOT NULL,
    verdict      TEXT NOT NULL,                      -- supported|partial|unsupported|unverifiable
    rationale    TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (claim_id, model)
);

-- Final cited output of a run. One row per (run, language); newest wins.
-- `ord` gives primary-first ordering (ord=0 = primary report).
CREATE TABLE IF NOT EXISTS reports (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id            INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    markdown          TEXT NOT NULL,
    language          TEXT NOT NULL DEFAULT 'en',      -- report output language code
    ord               INTEGER NOT NULL DEFAULT 0,      -- primary-first ordering (0 = primary)
    consensus_summary TEXT,
    disagreements     TEXT,                          -- where sources conflict/are uncertain
    comprehensiveness REAL,                          -- 0-1 coverage indicator
    certainty         REAL,                          -- 0-1 confidence indicator (grounding-weighted post-verify)
    ref_ids           TEXT,                          -- JSON array of source ids in [n] citation order
    grounding         TEXT,                          -- JSON: per-verdict claim counts + grounded share (post-verify)
    created_at        TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_reports_run ON reports(run_id);

-- Everything a run told the UI, in order. The SSE stream reads from here, so a
-- client can leave and come back. `payload` is the complete frame (with its seq).
-- Report text (`token`) rows only live until the finished report is stored.
CREATE TABLE IF NOT EXISTS run_events (
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    seq         INTEGER NOT NULL,
    type        TEXT    NOT NULL,
    payload     TEXT    NOT NULL,                   -- JSON
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (run_id, seq)
);

-- Research trail: the actual search queries issued per subtopic/round, with the
-- raw hit count. (Plain new table, so CREATE IF NOT EXISTS adds it to existing
-- DBs on the next startup.)
CREATE TABLE IF NOT EXISTS run_queries (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    subtopic_id INTEGER REFERENCES subtopics(id) ON DELETE SET NULL,
    round       INTEGER NOT NULL DEFAULT 1,
    query       TEXT    NOT NULL,
    hits        INTEGER NOT NULL DEFAULT 0,         -- raw candidates returned
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_run_queries_run ON run_queries(run_id);

-- Ask-the-Report: grounded follow-up Q&A answered ONLY from a run's gathered
-- sources (hybrid_search over its own chunks), with the cited source ids. Each
-- row is one question + its grounded answer; persisted so a reopened run keeps
-- its Q&A history. (Plain new table -> CREATE IF NOT EXISTS adds it on startup.)
CREATE TABLE IF NOT EXISTS run_asks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id      INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    question    TEXT    NOT NULL,
    answer      TEXT    NOT NULL,
    ref_ids     TEXT,                               -- JSON array of source ids cited in the answer
    grounded    INTEGER NOT NULL DEFAULT 1,         -- 0 when no relevant source text was found
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_run_asks_run ON run_asks(run_id);

-- =====================================================================
-- GitHub repo discovery (a separate lightweight flow; its own tables).
-- All plain new tables, so CREATE IF NOT EXISTS adds them to existing DBs
-- on the next startup (safe for Watchtower/GHCR volumes). No migration code.
-- =====================================================================

-- One saved search or trending run.
CREATE TABLE IF NOT EXISTS repo_searches (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    mode         TEXT    NOT NULL DEFAULT 'search',   -- 'search' | 'trending'
    query        TEXT,                                -- NL query (F2) or NULL (F1)
    intent       TEXT,                                -- planner-extracted job-to-be-done
    filters      TEXT,                                -- JSON: language,min_stars,license,pushed_after,hide_forks...
    ui_language  TEXT    NOT NULL DEFAULT 'tr',
    status       TEXT    NOT NULL DEFAULT 'created',  -- created|running|done|error|cancelled
    error        TEXT,
    run_id       INTEGER,                             -- nullable; set only when 'ask this repo' indexing is used
    comparison   TEXT,                                -- JSON: cross-repo comparison (persisted so a reopened search shows it)
    config       TEXT,                                -- JSON: this search's own settings (depth, active_llm)
    tokens_in    INTEGER NOT NULL DEFAULT 0,
    tokens_out   INTEGER NOT NULL DEFAULT 0,
    cost_usd     REAL    NOT NULL DEFAULT 0,
    llm_calls    INTEGER NOT NULL DEFAULT 0,
    created_at   TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- Same as run_events, for repo searches (their ids are a separate number range).
CREATE TABLE IF NOT EXISTS repo_events (
    search_id   INTEGER NOT NULL REFERENCES repo_searches(id) ON DELETE CASCADE,
    seq         INTEGER NOT NULL,
    type        TEXT    NOT NULL,
    payload     TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (search_id, seq)
);

-- One repo card returned by a search.
CREATE TABLE IF NOT EXISTS repo_cards (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id      INTEGER NOT NULL REFERENCES repo_searches(id) ON DELETE CASCADE,
    full_name      TEXT    NOT NULL,                  -- owner/repo
    url            TEXT    NOT NULL,
    description    TEXT,
    stars          INTEGER NOT NULL DEFAULT 0,
    forks          INTEGER NOT NULL DEFAULT 0,
    open_issues    INTEGER NOT NULL DEFAULT 0,
    language       TEXT,
    topics         TEXT,                              -- JSON array
    license        TEXT,
    pushed_at      TEXT,
    created_at_gh  TEXT,
    momentum       REAL,                              -- computed star-velocity / proxy
    readme_excerpt TEXT,
    ai_summary     TEXT,
    ai_problem     TEXT,
    ai_how         TEXT,
    ai_when        TEXT,
    ai_maturity    TEXT,
    why_relevant   TEXT,
    score          TEXT,                              -- JSON: relevance/popularity/momentum/activity/health + final
    raw            TEXT,                              -- JSON of the GitHub payload (truncated like sources.raw)
    ord            INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS ix_repo_cards_search ON repo_cards(search_id);

-- Tier-2 momentum history: periodic star/fork snapshots per repo.
CREATE TABLE IF NOT EXISTS repo_star_snapshots (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name    TEXT    NOT NULL,
    stars        INTEGER NOT NULL DEFAULT 0,
    forks        INTEGER NOT NULL DEFAULT 0,
    captured_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_repo_snap_name ON repo_star_snapshots(full_name, captured_at);

-- Saved collections of repos + their member items (MVP extra).
CREATE TABLE IF NOT EXISTS repo_collections (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS repo_collection_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    collection_id INTEGER NOT NULL REFERENCES repo_collections(id) ON DELETE CASCADE,
    full_name     TEXT    NOT NULL,
    url           TEXT,
    note          TEXT,
    added_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_repo_coll_items_coll ON repo_collection_items(collection_id);

-- "Ask this repo" grounded Q&A history, per (search, repo). Persisted so a
-- reopened search keeps its per-card question/answer history.
CREATE TABLE IF NOT EXISTS repo_asks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id   INTEGER NOT NULL REFERENCES repo_searches(id) ON DELETE CASCADE,
    full_name   TEXT    NOT NULL,
    question    TEXT    NOT NULL,
    answer      TEXT    NOT NULL,
    ref_ids     TEXT,                               -- JSON array of source ids cited
    grounded    INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS ix_repo_asks_search ON repo_asks(search_id, full_name);

-- Key-value app settings (persisted overrides: model map, weights, toggles).
CREATE TABLE IF NOT EXISTS app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL                              -- JSON
);
