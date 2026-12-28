# Advanced Web Search

**🌐 English · [Türkçe](README.tr.md)**

Ask a question. The app searches academic indexes and the web, scores what it finds, writes a report
with numbered citations, and then compares the cited claims with the text of their sources.

It runs on your own computer and opens in the browser. The language model can be the Claude Code, Codex
or OpenCode you already use, a local model through Ollama, your own server, or a cloud provider with an
API key. The app has no accounts and collects no usage data.

![A finished report with its sources, the result of the citation check and a second opinion](assets/screenshots/en/report.png)

*All pictures show made-up demo data. The studies, places and usage limits in them are fictional.*

- [What it does, and what it does not](#what-it-does-and-what-it-does-not)
- [Install and start](#install-and-start)
- [Use your Claude, Codex or OpenCode subscription](#use-your-claude-codex-or-opencode-subscription)
- [Other models](#other-models)
- [Features](#features)
- [Use it from your own agent (MCP)](#use-it-from-your-own-agent-mcp)
- [Settings and data folder](#settings-and-data-folder)
- [Security and privacy](#security-and-privacy)
- [Docker](#docker)
- [Licences](#licences)
- [Development](#development)

## What it does, and what it does not

1. **Plan.** The model splits your question into sub-questions. You can edit the plan before the search starts.
2. **Search.** OpenAlex, Crossref, arXiv, Europe PMC, Semantic Scholar, DOAJ, PubMed and the web, all
   without a key. Open-access full texts are read where available.
3. **Score.** Relevance, authority, recency, citations and type of evidence. You can see why a source was
   kept or dropped, and change the weights.
4. **Write.** The report is written from excerpts of the kept sources.
5. **Check.** A model compares cited claims with the source text and marks them *supported*,
   *partly supported*, *not supported* or *could not be checked*. If too many fail, the report is
   rewritten once.

Keep these limits in mind:

- **Only cited claims are checked.** A sentence without a citation is not checked. The number of checks
  per run is limited too: 20 at depth *Quick*, 30 at *Standard*, 40 at *Deep*, 60 at *Exhaustive*.
- **The check can be wrong.** A language model does it, and it can misread a source. The quality score is
  the app's own measurement, not proof that a report is right.
- **A citation's colour belongs to the source.** If one source is cited several times, every mark shows
  its most serious result. "Claims supported" at the top also counts partly supported ones.
- **Of most paywalled articles only the abstract is read.**
- **A source's score says how well it suits the question**, not whether it is right.

For an important decision, read the sources themselves.

## Install and start

There is no PyPI package yet, so install from a copy of this repository. If you prefer containers, see
[Docker](#docker).

You need:

- **Python 3.11 to 3.14.** If you have [uv](https://docs.astral.sh/uv/), it downloads Python when needed.
- **Node.js 20 or newer**, to build the web page during setup.
- **About 3.4 GB** for the two local models that search and rank texts, plus the installed packages.

**macOS and Linux**

```bash
git clone https://github.com/FurkanSahinnn/advanced-web-search.git
cd advanced-web-search
./setup.sh
./start.sh
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/FurkanSahinnn/advanced-web-search.git
cd advanced-web-search
powershell -ExecutionPolicy Bypass -File .\setup.ps1
powershell -ExecutionPolicy Bypass -File .\start.ps1
```

The app opens at <http://127.0.0.1:8787>. Press Ctrl+C in the terminal to stop it. Options go to the
start script, for example `./start.sh --port 9000 --no-browser`.

`./setup.sh --yes` asks no questions. `./setup.sh --help` lists the other options, such as conda. On
Windows they are called `-Yes`, `-Method`, `-Models` and so on.

**The first research takes longer**, because the two local models are downloaded from Hugging Face. To do
that in advance, run `./setup.sh --models` (Windows: `-Models`). Without them the app still works, but it
searches and ranks by shared words, which is less accurate. A warning tells you when that happens.

**To update**, run `git pull`, then setup and start again. Setup only redoes what is out of date.

## Use your Claude, Codex or OpenCode subscription

If one of these programs is installed and signed in on the same computer, the app can run it with your
account. You enter no API key.

| Program | Install | Sign in | Versions |
| --- | --- | --- | --- |
| Claude Code | `npm install -g @anthropic-ai/claude-code` | `claude auth login` | Developed against 2.1.358 |
| Codex | `npm install -g @openai/codex` | `codex login` | 0.179.0 or newer |
| OpenCode | `npm install -g opencode-ai` | `opencode auth login` | Developed against 1.19.6 and 2.6.7 |

1. Install the program and sign in, in a terminal.
2. Choose it on the home page, or under *Settings → Providers*. The app never picks one of these programs
   by itself.
3. If you like, open *Settings → Roles* to give planning, writing and checking different models. For
   Claude Code and Codex there are presets: *Balanced*, *Best* and *Economical*. For OpenCode you choose
   the models yourself.

![Choosing the program and the model on the home page](assets/screenshots/en/home.png)

To see what the app finds, run `./start.sh doctor` (Windows: `.\start.ps1 doctor`). It sends nothing to a
model.

**What it costs you.** Every call counts against the limits of your plan or your account with that
provider. The app shows an estimate of the calls before a run and, for Claude Code and Codex, how much of
your limits is left if the program reports it. With one report language, a *Quick* run
normally makes 6 to 8 calls and a *Deep* run 12 to 20.

**When a limit is reached** or you are signed out, the run pauses and keeps its work. Continue it later,
or continue with another provider. The app does not switch to another model by itself in this case.

**How the app runs the program:**

- Each call is a new process in an empty folder. The model gets no tools: no files, no shell, no web.
  Your MCP servers, plugins and instruction files are left out. This matters because the text it reads
  comes from unknown web pages. The app refuses versions that cannot be run this way.
- The app never reads or stores your login; the program uses its own. For OpenCode it reads the model
  provider section of your `opencode.json` and passes it to OpenCode, without storing it.
- API keys are removed from the program's environment, so a key set there is not billed by accident.
- Rules set by an administrator, and what the program itself logs or sends, are not under the app's control.

**You must follow your provider's terms** for this kind of use. Check them before you start, as they
differ and can change. This project is independent; Anthropic, OpenAI and OpenCode have not reviewed or
endorsed it.

**It does not work in Docker.** A container cannot start programs on your computer. Install the app
directly to use them.

**What has been tested:**

- Claude Code: tested with real answers.
- Codex and OpenCode: the real programs were tested, but complete answers came only from a local
  stand-in for the model server, not from the real services.
- Windows and macOS: automated checks are set up for both, but nobody has tried the app there by hand.

If something does not work, please open an issue with the output of `doctor`. Remove your account name and
folder paths first.

## Other models

![The provider settings](assets/screenshots/en/providers.png)

- **Ollama.** Install it from [ollama.com](https://ollama.com) and download a model, for example
  `ollama pull qwen3:8b`. The settings suggest one that fits your memory.
- **Your own server.** Any OpenAI-compatible server, such as LM Studio, llama.cpp or vLLM.
- **API key.** Anthropic, OpenAI, Google Gemini, Groq, DeepSeek or OpenRouter. Put it in a
  [`.env` file](#settings-and-data-folder), or enter it in the settings, where it is encrypted with a
  master password. You enter that password again after each start.

*Automatic* takes the first one that is available: a cloud provider with a key, your own server, then
Ollama. If a cloud provider or your own server fails and Ollama has a suitable model, the app uses that
and tells you. You can turn Ollama off in its settings.

## Features

- **Second opinion.** Another model checks the same claims against the same excerpts, without seeing the
  first result. By default the app looks for a model from another company. The report shows where the two
  disagree. Agreement is not proof: both can misread the same source.
- **Retraction warnings.** Publications with a DOI are looked up in Crossref, which includes the
  Retraction Watch data, and in OpenAlex. Retracted papers are marked and rank lower. "No notice found" does
  not mean that a paper is sound, and the app says which ones it could not check.
- **Search scope.** Limit a run to web or academic sources, to certain sites, or to a period.
- **Estimate.** Expected number of model calls before you start. After three finished runs of the same
  kind it is based on your own runs.
- **Runs in the background.** You can close the browser tab. If the app itself stops, the run can be
  resumed.
- **Several report languages.** The report can be written in Turkish, English, Spanish, French, German, Arabic,
  Russian and Chinese, up to five in one run. The interface is in English and Turkish.
- **Ask the report.** Follow-up questions are answered from the sources of that run only.
- **Export.** PDF (through the print dialog), Markdown, HTML, BibTeX, RIS and CSL-JSON.
- **Repo discovery.** Describe what you need, and the app finds, scores and explains GitHub repositories.
  It works without a token, but GitHub's limits are then low.

It also works on a small screen:

<img src="assets/screenshots/en/phone.png" alt="A report on a narrow screen" width="300">

## Use it from your own agent (MCP)

Claude Code, Codex and OpenCode can use the app as a tool: search for sources, start research, read
finished reports, ask them questions and find repositories. **The app must be running.**

*Settings → MCP* shows the exact commands for your computer. For an installation from this repository on
macOS or Linux they look like this:

```bash
claude mcp add --scope user advanced-web-search -- /path/to/advanced-web-search/.venv/bin/advanced-web-search mcp
codex mcp add advanced-web-search -- /path/to/advanced-web-search/.venv/bin/advanced-web-search mcp
opencode mcp add advanced-web-search -- /path/to/advanced-web-search/.venv/bin/advanced-web-search mcp
```

OpenCode 2 also needs `--global` after `add`. On Windows the program is
`.venv\Scripts\advanced-web-search.exe`.

The agent cannot change settings, read keys or delete anything. Research that it starts uses the model
chosen in the app, does not wait for you to approve the plan, and counts against your limits.

## Settings and data folder

No configuration is needed to start. For keys and other options, copy `.env.example` to `.env` and edit
it. Restart the app afterwards.

The app reads `.env` from these places. If a name is set more than once, the earlier place wins, and real
environment variables win over all of them:

1. the folder of this repository, when you run from it
2. the per-user folder:
   - Linux: `~/.local/share/advanced-web-search`
   - macOS: `~/Library/Application Support/advanced-web-search`
   - Windows: `%LOCALAPPDATA%\advanced-web-search`
3. the data folder, if `AWSEARCH_DATA_DIR` points somewhere else

A `.env` in any other folder you start the app from is **not** read, because it may belong to a downloaded
project. The start-up output shows which files were read and where the data is.

**The data folder** holds the database, the downloaded models and a cache of web requests. The app uses
the first that applies:

1. `AWSEARCH_DATA_DIR`
2. `data/` in this repository, if it already holds a database from an earlier version
3. the per-user folder above

To back up your work, stop the app and copy `lumina.db` from the data folder.

| Variable | Purpose |
| --- | --- |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `OPENROUTER_API_KEY` | Cloud models. *Automatic* prefers them in this order. |
| `AWSEARCH_OLLAMA_BASE_URL`, `AWSEARCH_LOCAL_MODEL` | Address of Ollama and the model to use |
| `AWSEARCH_CLI_CONCURRENCY` | How many processes of one CLI may run at once (default 2) |
| `TAVILY_API_KEY`, `BRAVE_API_KEY`, `AWSEARCH_SEARXNG_URL` | More web search |
| `CORE_API_KEY` | Searches CORE as well |
| `OPENALEX_API_KEY`, `SEMANTIC_SCHOLAR_API_KEY`, `GITHUB_TOKEN` | Higher limits at these services |
| `AWSEARCH_CONTACT_EMAIL` | Contact address, which some academic services ask for. It is sent with requests to all sources, web pages included. |
| `AWSEARCH_RERANK_MODEL` | Another ranking model, see [Licences](#licences) |
| `HF_TOKEN` | Hugging Face token for the model download |
| `AWSEARCH_HOST`, `AWSEARCH_PORT`, `AWSEARCH_ALLOWED_HOSTS` | Address the app listens on, and other names it may be opened under |
| `AWSEARCH_DATA_DIR`, `AWSEARCH_LOG_LEVEL` | Data folder and amount of logging |

## Security and privacy

**Do not put the app on the internet. It has no login.** Whoever can reach it can read your research,
start runs on your account and change settings.

- It listens on `127.0.0.1`, so other computers cannot reach it.
- It refuses requests under an unknown host name and API requests from other websites, so a page you visit
  cannot control it.
- **Other users of the same computer can reach it** while it runs. Do not run it on a shared computer if
  that is a problem.
- To open it from another device in a network you trust, set `AWSEARCH_HOST=0.0.0.0` and add the name or
  address you type to `AWSEARCH_ALLOWED_HOSTS`. Everyone in that network can then use it.
- Images from other servers in a report are shown as links and not loaded, because their address could
  carry text out.

**What leaves your computer:**

| What | Goes to |
| --- | --- |
| Search queries made from your question | The academic services listed above. For the web: search services such as DuckDuckGo, Brave, Mojeek, Startpage, Yahoo, Wikipedia and Grokipedia. Also Tavily, Brave Search API, CORE or SearXNG, if you set them up. |
| DOIs of sources found | Crossref, OpenAlex and Unpaywall |
| Requests for web pages and PDFs | The sites of the sources. They see your IP address. |
| Your question, source excerpts and the report | The model you chose, and the one you chose for a second opinion. With Ollama on your computer, this stays there. |
| Repo searches | GitHub |
| Download of the local models | Hugging Face |
| Check for a new version | GitHub, only when you press the button |
| Download of a price list, without any of your data | GitHub, by the LiteLLM library, when you use an API key, your own server or Ollama. `LITELLM_LOCAL_MODEL_COST_MAP=True` in `.env` turns it off. |

## Docker

Claude Code, Codex and OpenCode do not work in Docker. Use Ollama, your own server or an API key.
You need Docker with Compose 2.24 or newer.

**Prebuilt image.** Put [`docker-compose.user.yml`](docker-compose.user.yml) in an empty folder, with a
`.env` next to it if you need one:

```bash
docker compose -f docker-compose.user.yml up -d
```

Then open <http://localhost:8787>. There are two tags:

- `latest` is the newest released version. The file uses this one.
- `edge` is the current state of the `main` branch.

> **Note (December 2026):** No version has been released with these tags yet. Until that happens, `latest` is
> an older build that lacks much of what is described here, and `edge` appears with the next build of `main`.
> Build the image yourself (below) in the meantime.

**To update:**

```bash
docker compose -f docker-compose.user.yml pull
docker compose -f docker-compose.user.yml up -d
```

Updates are no longer automatic. If your file still has a `watchtower` service, replace the file with the
current one and run `docker compose -f docker-compose.user.yml up -d --remove-orphans` once. This removes
the old container.

**Build it yourself**, in a copy of this repository:

```bash
docker compose up --build -d
```

Your data is in the `aws-data` volume and survives updates and `docker compose down`. Adding `-v` to
`down` deletes it.

**Ollama.** The container looks for Ollama on your computer, at `http://host.docker.internal:11434`. On
Linux, Ollama accepts only local connections by default, so you may have to make it listen on the Docker
network (`OLLAMA_HOST`). Or run Ollama in a container as well, from a copy of this repository:

```bash
echo "AWSEARCH_OLLAMA_BASE_URL=http://ollama:11434" >> .env
docker compose --profile ollama up --build -d
docker compose exec ollama ollama pull qwen3:8b
```

The port is open to your own computer only. The compose file explains how to change that.

## Licences

The app is under the [MIT licence](LICENSE).

**The default ranking model is for non-commercial use only.** `jina-reranker-v2-base-multilingual` is
licensed under CC-BY-NC-4.0. For commercial use, get a licence from Jina AI or choose another model in
`.env` **before the first run**:

```bash
AWSEARCH_RERANK_MODEL=BAAI/bge-reranker-v2-m3
```

This one is multilingual, licensed under Apache 2.0 and about 2.3 GB. It has not been tested with this
app, and scores may turn out differently. If a chosen model cannot be loaded, the app may fall back to the
default one. To be sure, look into `models_cache` in the data folder: it should have no folder with `jina`
in its name.

The embedding model, `multilingual-e5-large`, is under the MIT licence.

## Development

```bash
./setup.sh                                      # once
uv run --locked --extra dev pytest -q           # backend tests: no network, no model
uv run --locked --extra dev ruff check .        # lint
.venv/bin/python scripts/dev.py                 # backend and frontend with hot reload, http://localhost:5173
python scripts/smoke_test.py ./start.sh         # starts the installed app and checks that it answers
```

In `frontend/`, with [pnpm](https://pnpm.io):

```bash
pnpm install --frozen-lockfile
pnpm run lint
pnpm run test
pnpm run check:i18n                             # every text exists in Turkish and English
pnpm run build
pnpm exec playwright install chromium           # once, for the next line
pnpm run e2e                                    # browser test against a mock backend, needs the build
```

| Folder | Contents |
| --- | --- |
| `backend/advanced_web_search/api` | HTTP API (FastAPI), request guard, event stream |
| `…/graph` | The research steps (LangGraph), background runs, repo discovery |
| `…/llm` | Model providers; `agent_cli` runs Claude Code, Codex and OpenCode |
| `…/sources`, `…/github` | Search services, full texts, retraction lookup, GitHub |
| `…/retrieval`, `…/embeddings`, `…/scoring` | Local search, local models, source scores |
| `…/db` | SQLite schema, migrations and queries |
| `frontend/src` | Web page (React, Vite, Tailwind); texts in `lib/i18n` |
| `tests`, `frontend/e2e` | Backend tests, browser test |

The API is documented at `/docs` while the app runs. Changes are listed in the [changelog](CHANGELOG.md).
