# Advanced Web Search

**🌐 English · [Türkçe](README.tr.md)**

> A local-first, login-free, multi-agent **deep-research workbench** that turns one question
> into a citation-verified report across the web *and* academic literature — scoring sources by
> **quality, not popularity**, and showing its work the whole way.

Runs with **zero API keys** out of the box (keyless web + academic sources and a local Ollama
model). Add a cloud key and it automatically upgrades the model. Everything — projects, runs,
sources, embeddings, claims and reports — lives in a single local SQLite file.

---

## Screenshots

**Home — ask a research question, choose search depth and report language(s)**

![Advanced Web Search — home page](assets/screenshots/01-home.png)

**Live research — the agent trace, topic graph and scored sources stream in real time**

![Advanced Web Search — live research run](assets/screenshots/02-research.png)

**Cited report — a synthesized answer with inline [n] citations and a consensus summary**

![Advanced Web Search — completed report](assets/screenshots/03-report.png)

---

## Table of contents

- [Screenshots](#screenshots)

1. [Why this project exists](#1-why-this-project-exists)
2. [Project structure](#2-project-structure)
3. [Installation & setup](#3-installation--setup)
   - [Run with Docker](#run-with-docker-recommended-for-deployment)
4. [Configuration](#4-configuration)
5. [Architecture reference](#5-architecture-reference)
6. [License](#6-license)

---

## 1. Why this project exists

Most "research" today happens in one of two places, and both are a poor fit for serious work:

**🔎 Popularity-ranked search engines** answer the question *"what is most clicked / most
optimized / most advertised?"* — not *"what is most credible, current and relevant to my
question?"* You get a ranked list of links with no reasoning, no academic depth, and no memory
of what you found yesterday.

**💬 Cloud chat / "deep research" tools** are opaque black boxes: they send your text to a
third party, hide *how* a source was chosen, can't be steered before they spend tokens, rarely
re-check their own citations, and keep none of it on your machine.

**Advanced Web Search is built for the researcher who needs to trust the result.** It is:

| | What that means in practice |
| --- | --- |
| **Local-first & private** | Embeddings, reranking, storage and search all run on your machine. Your text never has to leave it. No account, no telemetry. |
| **Quality over popularity** | Every kept source is scored on five transparent signals (relevance, authority, recency, citation impact, evidence type) and shows a *"why kept"* breakdown — never an opaque rank. |
| **Academic + web, in parallel** | Fans out across keyless web search **and** seven academic databases (OpenAlex, Crossref, arXiv, Europe PMC, Semantic Scholar, DOAJ, PubMed) at once. |
| **Steerable** | A human-in-the-loop **approval gate** lets you edit the nested sub-topic plan *before* expensive retrieval runs. |
| **Self-checking** | An **adversarial verifier** checks each inline citation against the source's *actual text* (embedding prefilter + LLM entailment) and labels it *supported / partial / unsupported / unverifiable* — kept separate from link-liveness — sending unsupported claims back for revision. |
| **Conflict-aware & traceable** | The report surfaces where sources **disagree** (not only where they agree), warns when evidence concentrates in a single **domain** (echo-chamber), and exposes a full **research trail** of every query issued and every source kept or dropped. |
| **Adaptive & self-assessing** | Coverage is graded by **reranker confidence (CRAG)** — weak sub-questions get a targeted extra round while well-covered ones exit early instead of burning the budget; every report carries a reference-free **quality scorecard** (groundedness, citation precision/coverage, answer relevance, source diversity). |
| **Learning retries** | An unsupported claim leaves a short **reflexion** note that steers a *targeted* re-search, and a contested verdict is re-checked by a **stronger model** — retries that learn, not blind repeats. Retrieval also uses **contextual** chunk prefixes + multi-query (paraphrase / step-back) expansion. |
| **Cost-transparent** | Per-run **token + cost** usage is tracked and shown live in the agent trace — free on local Ollama, an estimated $ with a cloud key. |
| **Ask the report** | After a run, ask follow-up questions answered **only** from that run's own sources, with inline citations (or an honest "not found"). |
| **Multilingual** | Local `multilingual-e5-large` embeddings with strong **Turkish** support; bilingual TR/EN UI; reports can be generated in **one or several languages in parallel**. |
| **Persistent** | Projects, runs, sources, claims and reports are saved in SQLite and revisitable — nothing is thrown away after a query. |
| **Guided setup, one-command launch** | `./setup.ps1` (or `./setup.sh`) installs & builds once; then `./start.ps1` / `./start.sh` launches instantly. No curl-pipe-bash. |

The reference point is **Feynman** (an arXiv-only, terminal-only, cloud-bound CLI). Advanced Web
Search is a GUI-first, offline-capable, multi-database alternative with persistent storage and
verifiable citations.

---

## 2. Project structure

### Visual — repository layout

```
advanced-web-search/
├── backend/
│   └── advanced_web_search/        # Python package (FastAPI + LangGraph)
│       ├── api/                    # FastAPI app + routers
│       │   ├── main.py             #   app factory, SPA mount, /api router wiring
│       │   ├── routes_research.py  #   start a run, SSE trace stream, approve/cancel
│       │   ├── routes_projects.py  #   projects CRUD + per-run reports
│       │   ├── routes_sources.py   #   sources, per-source citation, reports
│       │   ├── routes_settings.py  #   model/weights settings, LLM connection test
│       │   └── routes_export.py    #   BibTeX / RIS / CSL / Markdown / printable HTML
│       ├── graph/                  # the multi-agent orchestration graph
│       │   ├── builder.py          #   wires the LangGraph DAG + HITL interrupt + loops
│       │   ├── runner.py           #   drives a run, resumes, streams custom events
│       │   ├── state.py            #   ResearchState (typed shared state)
│       │   ├── events.py           #   SSE event emitter
│       │   └── nodes/              #   one file per agent:
│       │       ├── planner.py      #     splits the question into sub-topics
│       │       ├── moderator.py    #     adds missing angles (STORM-style)
│       │       ├── approval.py     #     human-in-the-loop gate (interrupt)
│       │       ├── researcher.py   #     parallel fan-out + query expansion + full-text
│       │       ├── ranker.py       #     multi-signal scoring + filtering
│       │       ├── gap.py          #     gap analysis → loop back for more rounds
│       │       ├── synthesizer.py  #     writes the cited report (multi-lang) + consensus/disagreements
│       │       ├── verifier.py     #     adversarial re-check: link-liveness + claim entailment
│       │       └── finalizer.py    #     packages + finishes the run
│       ├── sources/                # search providers (base + registry + 13 providers)
│       │   ├── web_*.py            #   DuckDuckGo, SearXNG, Tavily, Brave
│       │   ├── academic_*.py       #   OpenAlex, Crossref, arXiv, Europe PMC,
│       │   │                       #   Semantic Scholar, DOAJ, PubMed, CORE, Unpaywall
│       │   ├── snowball.py         #   citation snowballing (OpenAlex refs/cites)
│       │   └── fulltext.py         #   OA PDF → text extraction
│       ├── retrieval/              # dedup + sqlite-vec vector store
│       ├── scoring/                # weighted source ranker (the score formula)
│       ├── embeddings/             # multilingual-e5-large embedder + jina-reranker-v2 (fastembed ONNX)
│       ├── llm/                    # provider routing (Ollama/cloud) + RAM-based model pick
│       ├── db/                     # SQLite schema, migrations, repositories
│       ├── models/                 # Pydantic request/response schemas
│       ├── utils/                  # safe HTTP (SSRF guard) + text helpers
│       ├── config.py               # settings, depth presets, report-language config
│       ├── export.py               # citation/report exporters
│       ├── cli.py / __main__.py    # `advanced-web-search` entry point
│       └── web/                    # built SPA (generated by the frontend build; git-ignored)
├── frontend/
│   └── src/                        # React 19 + Vite + Tailwind single-page app
│       ├── pages/                  #   Home, Research, Settings, About (project structure)
│       ├── components/             #   AgentTrace, TopicGraph, SourceTable, ReportView,
│       │   │                       #   ResearchTrail, SourceDiversity, ExportMenu, ApprovalPanel, …
│       │   └── ui/                 #   small design-system primitives (button, card, …)
│       └── lib/                    #   api client, SSE stream, i18n, types, languages
├── scripts/                        # dev.py (concurrent backend+frontend hot reload)
├── tests/                          # offline end-to-end graph tests (deterministic fakes)
├── brand/                          # logo / brand assets
├── setup.ps1 / setup.sh            # guided first-time setup (pick env, install, build SPA)
├── start.ps1 / start.sh            # one-command launchers (after setup)
├── Dockerfile                      # multi-stage build (SPA + Python runtime)
├── docker-compose.yml              # one-command containerized deployment
├── .dockerignore                   # keeps the build context lean
├── pyproject.toml                  # Python package + dependencies
└── .env.example                    # all (optional) configuration keys
```

### Visual — the agent pipeline

```mermaid
flowchart TD
  Q(["Question"]) --> P["🧭 Planner — split into sub-questions"]
  P --> M["🔍 Moderator — add missing angles (STORM)"]
  M --> A{"👤 Approval gate (human-in-the-loop)"}
  A -->|"user edits / approves"| R["📚 Researcher — parallel fan-out + query expansion"]
  R --> RK["⚖️ Ranker — multi-signal score + filter"]
  RK --> G{"🕳️ Gap analysis — coverage sufficient? (CRAG)"}
  G -->|"weak → new round"| R
  G -->|"sufficient"| SY["✍️ Synthesizer — cited report (streaming, multi-language parallel)"]
  SY --> V{"🛡️ Verifier — link liveness + claim↔source entailment"}
  V -->|"dead links → rewrite"| SY
  V -->|"sources don't support → re-research"| R
  V -->|"clean"| F["✅ Finalizer — package + export"]
  F --> E(["Cited report"])
```

### Written — how the layers fit together

- **Frontend (`frontend/`)** — a three-pane React workspace: a live **agent trace** (server-sent
  events), an interactive **topic graph**, and the **report + source table** with per-source
  scoring chips. Talks to the backend only through `/api` (JSON) and an SSE stream.
- **API (`backend/.../api/`)** — FastAPI serves both the JSON API under `/api` and the built SPA
  as a catch-all, so the whole app is one process on one port.
- **Orchestration (`backend/.../graph/`)** — a **LangGraph** state machine runs the agent pipeline
  above. It checkpoints to SQLite (so a run can pause at the approval gate and resume), loops for
  gap-filling and citation repair, and streams every step to the UI.
- **Retrieval & scoring (`sources/`, `retrieval/`, `scoring/`, `embeddings/`)** — providers fan
  out in parallel; results are de-duplicated, embedded and reranked locally with `multilingual-e5-large`, fused
  with keyword search via Reciprocal Rank Fusion, then scored by the transparent weighted formula.
- **LLM (`llm/`)** — a hybrid router: it uses a local Ollama model by default and automatically
  upgrades to a cloud provider the moment an API key is present.
- **Storage (`db/`)** — a single SQLite file holds relational data **and** the vector index
  (`sqlite-vec`) **and** full-text search (FTS5). One file you can copy, back up, or delete.

---

## 3. Installation & setup

> **Just want to deploy it?** Skip straight to [Run with Docker](#run-with-docker-recommended-for-deployment)
> — one command, no Python/Node toolchain needed on the host.

### Prerequisites

- **Python 3.11–3.13** — required (the backend runtime).
- **Node 18+ and `pnpm`** — *optional*, only needed to build the SPA from source. Not needed at
  runtime once `backend/advanced_web_search/web/` exists.
- **Ollama** — *optional*, install from <https://ollama.com> for a fully offline LLM.
- **API keys** — *optional*; any cloud key auto-upgrades the default model.
- **Docker** — *optional*; an alternative to the steps below that needs neither Python nor Node on
  the host. See [Run with Docker](#run-with-docker-recommended-for-deployment).

### Step 1 — Get the code

```bash
git clone https://github.com/FurkanSahinnn/advanced-web-search.git
cd advanced-web-search
```

### Step 2 — (Recommended) create a Python environment

Using **conda**:

```bash
conda create -n myenv python=3.12 -y
conda activate myenv
```

> If you skip this, `setup` offers a local `.venv` as a fallback. Activate a conda env first and
> `setup` will offer to install straight into that env.

### Step 3 — Install once, then launch

First-time setup asks how to install (conda / venv / system Python), installs the backend
(`pip install -e .`), builds the SPA, and records your chosen interpreter in `.awsearch_env`:

**Windows (PowerShell):**

```powershell
./setup.ps1
```

**macOS / Linux:**

```bash
./setup.sh
```

Then launch any time — this reads your saved environment and serves the app at
**http://127.0.0.1:8787** (opening your browser):

**Windows (PowerShell):**

```powershell
./start.ps1
```

**macOS / Linux:**

```bash
./start.sh
```

Pass-through flags work, e.g. `./start.ps1 --port 9000 --no-browser`.

> **First run downloads the local models.** On a fresh machine the first research run lazily
> downloads the multilingual embedding + reranker models (~2.3 GB) from HuggingFace, so that run is
> slower and the trace shows a *"Loading embedding model…"* line while it fetches. It is a **one-time**
> cost — the cache lives in your data dir (`AWSEARCH_DATA_DIR`) and every later run starts in seconds.
> To avoid the mid-run wait, let `setup` pre-download them (it offers to), or warm them up manually:
>
> ```bash
> python -c "from advanced_web_search.embeddings import embedder, reranker; embedder.warm_up(); reranker.warm_up()"
> ```
>
> Set `HF_TOKEN` in `.env` for faster, rate-limit-free downloads.

### Step 4 — (Optional) enable a fully-offline local model

Install [Ollama](https://ollama.com), then pull a model sized to your machine (auto-detected):

```bash
ollama pull qwen3:8b      # good default for ~16–32 GB RAM
```

### Step 5 — (Optional) add cloud API keys

```bash
cp .env.example .env      # then edit .env and uncomment the keys you want
```

Adding any cloud key (e.g. `ANTHROPIC_API_KEY`) automatically upgrades the LLM — no further
configuration needed. See [Configuration](#4-configuration).

### Manual install (if you'd rather not use the launcher)

```bash
pip install -e .                          # backend (editable)
pnpm --dir frontend install               # frontend deps
pnpm --dir frontend build                 # builds into backend/.../web/
python -m advanced_web_search             # launch (http://127.0.0.1:8787)
```

### Development mode (hot reload)

```bash
python scripts/dev.py                     # backend :8787 + Vite :5173 (proxies /api)
```

Open **http://localhost:5173** while developing.

### Running the tests

```bash
pip install -e ".[dev]"                   # ruff + pytest + pytest-asyncio
pytest tests/ -q                          # deterministic, fully offline (no LLM/network)
```

### Run with Docker (recommended for deployment)

If you'd rather not install Python, Node and pnpm on the host, the project ships a multi-stage
**Dockerfile** and a **docker-compose.yml**. The image builds the SPA and the Python backend, then
serves the whole app from one container on port **8787**.

**Prerequisite:** [Docker](https://docs.docker.com/get-docker/) with Compose v2.24+ (`docker compose version`).

```bash
git clone https://github.com/FurkanSahinnn/advanced-web-search.git
cd advanced-web-search

# (optional) add API keys / overrides — the file is read automatically if present
cp .env.example .env        # then edit .env

docker compose up --build   # build the image and start the app
```

Open **http://localhost:8787**. To run it detached, use `docker compose up --build -d`; stop it with
`docker compose down` (your data is preserved — see below).

**What's persisted.** All state — the SQLite database, the downloaded embedding-model cache
(`multilingual-e5-large`, ~2 GB pulled on the **first** run, so that run is slower) and the HTTP cache —
lives in the named Docker volume `aws-data` (mounted at `/data`). It survives `docker compose down`
and image rebuilds. Remove it with `docker compose down -v` only if you want a clean slate.

**Connecting an LLM.** The app runs key-free against web + academic sources, but a report needs an
LLM. Two options:

- **Cloud key (simplest):** put e.g. `ANTHROPIC_API_KEY=...` in `.env` and `docker compose up` — the
  key is passed into the container and the model auto-upgrades. Nothing else to configure.
- **Local Ollama:**
  - *Ollama on the host* — the compose file already points the container at
    `http://host.docker.internal:11434`, so a host install just works (`ollama pull qwen3:8b`).
  - *Bundled Ollama container* — start the optional service and pull a model into it:
    ```bash
    docker compose --profile ollama up --build -d
    docker compose exec ollama ollama pull qwen3:8b
    # then set AWSEARCH_OLLAMA_BASE_URL=http://ollama:11434 in .env and re-up
    ```

> **Tip — reuse an existing local cache.** If you've already run the app natively, you can bind-mount
> your local `./data` instead of the named volume (so the container reuses the already-downloaded
> models and DB) by changing the `app` volume in `docker-compose.yml` to `- ./data:/data`. On
> **Linux**, first give the directory to the container's user, which runs as UID `10001`:
> `sudo chown -R 10001:10001 ./data` (otherwise the unprivileged process can't write the DB). On
> Docker Desktop (Windows/macOS) this isn't needed.

### Easy install — auto-updating, no building

For non-developers who just want to **run** the app and always stay current. This path pulls a
prebuilt image from GitHub Container Registry, so there's **nothing to clone and nothing to build**;
a small [Watchtower](https://containrrr.dev/watchtower/) helper keeps it updated automatically every
time a new version is published.

**Prerequisite:** Docker with Compose v2. You only need the **`docker-compose.user.yml`** file
([download it here](https://github.com/FurkanSahinnn/advanced-web-search/blob/main/docker-compose.user.yml)).

```bash
# Put docker-compose.user.yml in an empty folder
# (optional: a .env with API keys next to it), then:
docker compose -f docker-compose.user.yml up -d
```

Open **http://localhost:8787**. When a new version ships, Watchtower pulls it and restarts the app on
its own — your data (the `aws-data` volume) and your `.env` are never touched, and the database
upgrades itself on startup. To update immediately instead of waiting on the hourly check:
`docker compose -f docker-compose.user.yml pull && docker compose -f docker-compose.user.yml up -d`.

---

## 4. Configuration

A `.env` file is **completely optional** — Advanced Web Search runs with zero keys. Copy
`.env.example` to `.env` and set only what you want:

| Key | Purpose |
| --- | --- |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` / `GROQ_API_KEY` / `DEEPSEEK_API_KEY` / `OPENROUTER_API_KEY` | Auto-upgrade the LLM (priority: Anthropic > OpenAI > Gemini > Groq > DeepSeek > OpenRouter). |
| `AWSEARCH_OLLAMA_BASE_URL` | Custom Ollama endpoint (default `http://localhost:11434`). |
| `AWSEARCH_LOCAL_MODEL` | Force a specific local model instead of the RAM-based auto-pick. |
| `TAVILY_API_KEY` / `BRAVE_API_KEY` | Optional managed / independent web search. |
| `AWSEARCH_SEARXNG_URL` | Optional self-hosted SearXNG instance. |
| `OPENALEX_API_KEY` / `SEMANTIC_SCHOLAR_API_KEY` / `CORE_API_KEY` | Higher academic rate limits + extra ranking signals + OA full text. |
| `AWSEARCH_CONTACT_EMAIL` | Polite-pool email for Crossref / Unpaywall / OpenAlex. |
| `HF_TOKEN` | HuggingFace token — faster, rate-limit-free first-run download of the embedding + reranker models (~2.3 GB). The models are public, so this is optional; it only speeds up that one-time fetch. |
| `AWSEARCH_HOST` / `AWSEARCH_PORT` / `AWSEARCH_DATA_DIR` / `AWSEARCH_LOG_LEVEL` | Server + storage overrides. |
| `AWSEARCH_ALLOWED_HOSTS` | Comma-separated names/IPs the app may be opened under besides `localhost` (LAN or reverse proxy). Other hosts get a 403. The app has no login, so expose it with care. |

> ⚠️ **Never commit your real `.env`.** It is already git-ignored. If a key ever leaks, rotate it.

---

## 5. Architecture reference

| Layer | Stack |
| --- | --- |
| Frontend | React 19, Vite, Tailwind, `@xyflow/react`, react-markdown + KaTeX |
| API | FastAPI + `sse-starlette` (JSON under `/api`, SSE trace stream) |
| Orchestration | LangGraph (multi-node agent graph, SQLite checkpointer, HITL interrupt) |
| LLM | LiteLLM — hybrid routing between local Ollama and cloud providers |
| Embeddings / rerank | `fastembed` ONNX: `multilingual-e5-large` embeddings + `jina-reranker-v2` (multilingual) |
| Storage / retrieval | SQLite + `sqlite-vec` + FTS5, fused with RRF |

**Source-scoring formula** (weights normalized to sum to 1):

```
final_score = 0.40·relevance + 0.15·authority + 0.15·recency
            + 0.15·citation_impact + 0.15·evidence
```

A source is kept when `final_score ≥ keep_threshold` (default `0.45`); weights and threshold are
adjustable in Settings.

---

## 6. License

[MIT](LICENSE) © Advanced Web Search contributors.
