// A stand-in for the backend: it speaks the same API and plays one scripted
// piece of research, so the interface can be tested without a network or a
// model. It also serves the built interface.
//
//   node e2e/mock-server.mjs [port] [folder with the built interface]
//
// POST /__state changes how it behaves ({"reset": true} starts over) and
// returns the requests it has received so far.
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import {
  CLAIMS,
  CLI_IDS,
  cliStatus,
  CLOUD_DEFAULTS,
  iso,
  QUESTION,
  REPORT,
  REPORT_TEXT,
  REVIEWS,
  SEARCH_PROVIDERS,
  SOURCES,
  SUBTOPICS,
} from "./mock-data.mjs";

const here = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.argv[2] || 4179);
const WEB = path.resolve(
  process.argv[3] || path.join(here, "../../backend/advanced_web_search/web"),
);
const AUTO = { kind: "auto", provider: null, model: null, effort: null };
const ROLES = ["planner", "moderator", "synthesizer", "verifier", "repo_planner", "repo_explainer"];

const fresh = () => ({
  cli: { claude: "ready", codex: "ready", opencode: "not_installed" },
  cliCustom: {},
  // Saved settings, changed by PATCH /api/settings
  active_llm: AUTO,
  model_map: Object.fromEntries(ROLES.map((r) => [r, null])),
  depth: "quick",
  require_approval: false,
  keep_threshold: 0.45,
  weights: { relevance: 0.4, authority: 0.15, recency: 0.15, citation_impact: 0.15, evidence: 0.15 },
  use_local_llm: true,
  ollama_base_url: "http://localhost:11434",
  local_model: null,
  custom_base_url: null,
  custom_model: null,
  // Behaviour
  ollama: [], // installed models
  cloud: [], // providers with a key
  pace: 15, // ms between two events of a run
  pause: "rate_limit", // why a new run stops half-way; null = it does not
  phase2: true, // false = a backend without the newer endpoints
  estimate: { calls_min: 12, calls_max: 20, tokens_min: 90_000, tokens_max: 160_000, basis: "history", runs_considered: 4 },
  mcp: { available: true, reason: null },
  update: { latest: "0.2.0", update_available: true, error: null },
  opinionError: null,
  project: null, // the last body of POST /api/projects
  log: [],
});
let S = fresh();

// ----- The run -----

const SETTLED = ["awaiting_approval", "paused", "done", "error", "cancelled"];

let run = null;
function newRun(config = {}, status = "running") {
  run?.streams.forEach((s) => s.end());
  run = {
    row: {
      id: 70,
      project_id: 7,
      thread_id: "t",
      status,
      pause_reason: null,
      pause_message: null,
      pause_provider: null,
      resume_at: null,
      config,
      error: null,
      started_at: iso(-3),
      finished_at: null,
      tokens_in: 0,
      tokens_out: 0,
      cost_usd: 0,
      llm_calls: 0,
    },
    events: [],
    streams: new Set(),
    report: null,
    claims: [],
    reviewing: false, // a second opinion is under way on a finished run
  };
  return run;
}

function emit(r, type, data = {}, node = null, message = null) {
  const ev = { type, run_id: r.row.id, seq: r.events.length + 1, node, message, data };
  r.events.push(ev);
  for (const s of r.streams) s.write(`id: ${ev.seq}\ndata: ${JSON.stringify(ev)}\n\n`);
}

function settle(r, status, over = {}) {
  Object.assign(r.row, { status }, over);
  r.streams.forEach((s) => s.end());
  r.streams.clear();
}

/** Emits one step after the other; stops when the run was replaced. */
async function play(r, steps) {
  for (const step of steps) {
    await new Promise((done) => setTimeout(done, S.pace));
    if (r !== run) return;
    if (typeof step === "function") step();
    else emit(r, ...step);
  }
}

const tokens = (text) =>
  text.match(/\S+\s*/g).map((w) => ["token", { text: w, language: "en" }, "synthesizer"]);

const collect = () => [
  ["run_started"],
  ["node_started", {}, "planner", "Decomposing the research question"],
  ...SUBTOPICS.map((s) => ["subtopic", { subtopic: s }, "planner"]),
  ["node_finished", {}, "planner"],
  ["node_started", {}, "researcher", "Retrieving sources (round 1)"],
  ["log", {}, "researcher", 'search: "semaglutide outcomes" -> querying 5 providers'],
  ["query", { query: "semaglutide outcomes", hits: 5, subtopic_id: 1, round: 1 }, "researcher"],
  ...SOURCES.map((s) => ["source_found", { source: { ...s, score: null } }, "researcher"]),
  ["node_finished", {}, "researcher"],
  ["node_started", {}, "ranker", "Scoring sources"],
  ...SOURCES.map((s) => ["source_scored", { source_id: s.id, score: s.score, kept: true }, "ranker"]),
  ["node_finished", {}, "ranker"],
  ["llm_warning", { kind: "timeout", message: "No output for 120 s; retried.", provider: "claude" }],
  ["node_started", {}, "synthesizer", "Writing the report"],
];

const write = (r) => [
  ["report_reset", { language: "en" }, "synthesizer"],
  ...tokens(REPORT_TEXT),
  () => {
    r.report = { ...REPORT };
    emit(r, "report", { report: r.report }, "synthesizer");
  },
  ["node_finished", {}, "synthesizer"],
  ["node_started", {}, "verifier", "Verifying citations"],
  () => {
    r.claims = structuredClone(CLAIMS);
    for (const c of r.claims) emit(r, "claim", { claim: c }, "verifier");
  },
  ...CLAIMS.flatMap((c) =>
    c.citations.map((x) => [
      "citation_verified",
      { source_id: x.source_id, support: x.support, verified: true },
      "verifier",
    ]),
  ),
  ["node_finished", {}, "verifier"],
  [
    "run_cost",
    { cost: { prompt_tokens: 127_400, completion_tokens: 12_600, total_tokens: 140_000, cost_usd: 0, calls: 14 } },
    "finalizer",
  ],
];

const finish = (r) => [
  ["run_finished", { status: "done" }, "finalizer", "Run complete"],
  () => settle(r, "done", { finished_at: iso(0), llm_calls: 14, tokens_in: 127_400, tokens_out: 12_600 }),
];

const pauseRun = (r, reason) => [
  ...tokens(REPORT_TEXT).slice(0, 12),
  () => {
    const limited = reason === "rate_limit";
    const pause = {
      reason,
      message: limited ? "The usage limit of Claude Code was reached." : "",
      provider: S.active_llm.provider ?? "claude",
      resume_at: limited ? iso(131) : null,
    };
    emit(r, "run_paused", pause);
    settle(r, "paused", {
      pause_reason: reason,
      pause_message: pause.message,
      pause_provider: pause.provider,
      resume_at: pause.resume_at,
    });
  },
];

const review = (r, model) => {
  const checked = r.claims.length;
  const stands = (verdict) => verdict === "supported" || verdict === "partial";
  const agreed = r.claims.filter(
    (c) => stands(REVIEWS[c.id][0]) === stands(c.citations[0].support),
  ).length;
  const result = { model, checked, agreed, disagreed: checked - agreed, error: S.opinionError };
  return [
    ["second_opinion_started", { model, total: checked }],
    ...r.claims.map((c) => () => {
      const [verdict, rationale] = REVIEWS[c.id];
      c.reviews.push({ model, verdict, rationale, created_at: iso(0) });
      emit(r, "claim_review", { claim_id: c.id, model, verdict, rationale });
    }),
    () => {
      r.report.second_opinion = { ...result, status: S.opinionError ? "error" : "done" };
      emit(r, "second_opinion_finished", result);
    },
  ];
};

const proceed = (r) => {
  const second = r.row.config.second_opinion;
  return [
    ...write(r),
    // The claims exist only once the report is written.
    () => void play(r, [...(second?.enabled ? review(r, second.model) : []), ...finish(r)]),
  ];
};

function startRun(body) {
  const r = newRun({
    depth: body.depth ?? S.depth,
    report_languages: body.report_languages,
    require_approval: body.require_approval ?? S.require_approval,
    active_llm: S.active_llm,
    ...(S.phase2 ? { scope: body.scope, second_opinion: body.second_opinion } : {}),
  });
  if (r.row.config.require_approval)
    void play(r, [
      ...collect().slice(0, 6),
      () => {
        emit(r, "awaiting_approval", { subtopics: SUBTOPICS }, "approval");
        settle(r, "awaiting_approval");
      },
    ]);
  else void play(r, [...collect(), ...(S.pause ? pauseRun(r, S.pause) : proceed(r))]);
}

function resumeRun() {
  Object.assign(run.row, { status: "running", pause_reason: null, pause_message: null, resume_at: null });
  void play(run, [["run_started"], ["node_started", {}, "synthesizer", "Writing the report"], ...proceed(run)]);
}

/** A run that was finished before the page is opened. */
function finishedRun({ opinion, ...config }) {
  const r = newRun(config, "done");
  for (const e of collect()) emit(r, ...e);
  r.report = { ...REPORT };
  r.claims = structuredClone(CLAIMS);
  for (const step of opinion ? review(r, opinion) : []) {
    if (typeof step === "function") step();
    else emit(r, ...step);
  }
  emit(r, "run_finished", { status: "done" }, "finalizer");
}

// ----- Settings -----

function settings() {
  const { kind, provider, model, effort } = S.active_llm;
  const cloud = S.cloud[0];
  let mode = "none";
  let id = "ollama_chat/qwen3:8b";
  let active = provider;
  if (kind === "cli") {
    mode = "cli";
    id = `cli/${provider}/${model ?? "default"}${effort ? `#${effort}` : ""}`;
  } else if (kind === "cloud" && S.cloud.includes(provider)) {
    mode = "cloud";
    id = model ?? CLOUD_DEFAULTS[provider];
  } else if (kind === "auto" && cloud) {
    mode = "cloud";
    active = cloud;
    id = CLOUD_DEFAULTS[cloud];
  } else if ((kind === "auto" || kind === "ollama") && S.ollama.length > 0) {
    mode = "local";
    active = "ollama";
    id = `ollama_chat/${S.local_model ?? S.ollama[0]}`;
  }
  return {
    model_map: S.model_map,
    weights: S.weights,
    require_approval: S.require_approval,
    use_local_llm: S.use_local_llm,
    keep_threshold: S.keep_threshold,
    max_subtopics: 6,
    results_per_source: 8,
    depth: S.depth,
    max_research_rounds: 2,
    gap_min_sources: 3,
    query_variants: 3,
    snowball_top_k: 5,
    depth_presets: {},
    hardware: {
      total_ram_gb: 32,
      available_ram_gb: 18.4,
      cpu_count: 12,
      recommended_local_model: "qwen3:14b",
      options: [{ model: "qwen3:14b", label: "Qwen3 14B", min_ram_gb: 16, fits: true }],
    },
    llm: {
      mode,
      active_provider: mode === "none" ? null : active,
      note: mode === "none" ? "no_key" : null,
      default_model: id,
      effective_models: Object.fromEntries(ROLES.map((r) => [r, S.model_map[r] ?? id])),
      cloud_providers: S.cloud,
      ollama_available: S.ollama.length > 0,
      ollama_models: S.ollama,
    },
    providers: [
      ...SEARCH_PROVIDERS.map(([name, k, available, requires_key]) => ({
        name,
        kind: k,
        available,
        requires_key,
        note: null,
      })),
      ...Object.keys(CLOUD_DEFAULTS).map((name) => ({
        name,
        kind: "cloud",
        available: S.cloud.includes(name),
        requires_key: true,
        note: null,
        key_set: S.cloud.includes(name),
        key_source: S.cloud.includes(name) ? "env" : null,
        key_hint: null,
      })),
    ],
    vault: { configured: false, unlocked: false, providers: [] },
    active_llm: S.active_llm,
    custom_endpoint: { base_url: S.custom_base_url, model: S.custom_model, key_set: false },
    ollama_base_url: S.ollama_base_url,
    local_model: S.local_model,
    cloud_defaults: CLOUD_DEFAULTS,
    github_key_set: false,
  };
}

function patchSettings(body) {
  const defaults = fresh();
  for (const [key, value] of Object.entries(body))
    S[key] =
      key === "model_map" && value
        ? { ...S.model_map, ...value }
        : (value ?? defaults[key]);
}

const mcpClients = () => [
  {
    id: "claude",
    label: "Claude Code",
    command: "claude mcp add advanced-web-search -- advanced-web-search mcp",
    config_snippet: null,
    config_path_hint: null,
  },
  {
    id: "codex",
    label: "Codex",
    command: "codex mcp add advanced-web-search -- advanced-web-search mcp",
    config_snippet: '[mcp_servers.advanced-web-search]\ncommand = "advanced-web-search"\nargs = ["mcp"]',
    config_path_hint: "~/.codex/config.toml",
  },
  {
    id: "opencode",
    label: "OpenCode",
    command: null,
    config_snippet: JSON.stringify(
      { mcp: { "advanced-web-search": { type: "local", command: ["advanced-web-search", "mcp"] } } },
      null,
      2,
    ),
    config_path_hint: "~/.config/opencode/opencode.json",
  },
];
const MCP_TOOLS = [
  { name: "start_research", description: "Start a research run and return its id." },
  { name: "get_status", description: "Progress of a run, or why it is paused." },
  { name: "get_report", description: "The finished report with its sources and verdicts." },
  { name: "search_sources", description: "Search the sources collected by a run." },
];

// ----- HTTP -----

const project = () => ({
  id: 7,
  title: S.project?.query ?? QUESTION,
  root_query: S.project?.query ?? QUESTION,
  language: "en",
  report_languages: ["en"],
  status: run?.row.status ?? "done",
  created_at: iso(-60),
  updated_at: iso(-3),
});

function projectDetail() {
  if (!run) return [404, { detail: "project not found" }];
  const { row, report, claims } = run;
  const sources = S.phase2
    ? SOURCES
    : SOURCES.map((s) => ({ ...s, integrity: undefined }));
  return [
    200,
    {
      project: project(),
      latest_run: row,
      subtopics: report ? SUBTOPICS : [],
      report,
      reports: report ? [report] : [],
      sources: report ? sources : [],
      claims,
      queries: [],
      asks: [],
    },
  ];
}

/** [method, path, handler(params, body, query)]; the handler returns [status, body]. */
const routes = [
  ["GET", "/api/health", () => [200, { status: "ok", version: "0.1.0" }]],
  ["GET", "/api/settings", () => [200, settings()]],
  [
    "PATCH",
    "/api/settings",
    (_, body) => {
      patchSettings(body);
      return [200, settings()];
    },
  ],
  [
    "GET",
    "/api/settings/cli-providers",
    () => [200, CLI_IDS.map((id) => cliStatus(id, S.cli[id], S.cliCustom[id]))],
  ],
  [
    "POST",
    "/api/settings/cli-providers/:id/refresh",
    ({ id }) => {
      S.cliCustom[id] = { ...S.cliCustom[id], checked_at: iso(0) };
      return [200, cliStatus(id, S.cli[id], S.cliCustom[id])];
    },
  ],
  [
    "POST",
    "/api/settings/cli-providers/:id/test",
    () => [200, { ok: true, latency_ms: 2840, sample: "OK", error: null }],
  ],
  ["GET", "/api/projects", () => [200, run ? [project()] : []]],
  [
    "POST",
    "/api/projects",
    (_, body) => {
      S.project = body;
      startRun(body);
      return [200, { project: project(), run: run.row }];
    },
  ],
  ["GET", "/api/projects/:id", projectDetail],
  [
    "POST",
    "/api/runs/:id/resume",
    () => {
      if (run.row.status === "running") return [409, { detail: "This run is not paused." }];
      resumeRun();
      return [200, run.row];
    },
  ],
  [
    "POST",
    "/api/runs/:id/approve",
    () => {
      run.row.status = "running";
      const rest = collect().filter(([type, , node]) => type !== "run_started" && node !== "planner");
      void play(run, [["run_started"], ...rest, ...proceed(run)]);
      return [200, { ok: true }];
    },
  ],
  [
    "POST",
    "/api/runs/:id/cancel",
    () => {
      emit(run, "run_finished", { status: "cancelled" });
      settle(run, "cancelled");
      return [200, { ok: true }];
    },
  ],
];

const newerRoutes = [
  ["GET", "/api/version", () => [200, { current: "0.1.0" }]],
  [
    "POST",
    "/api/version/check",
    () => [200, { current: "0.1.0", url: "https://github.com/example/releases", ...S.update }],
  ],
  [
    "GET",
    "/api/estimate",
    (_params, _body, query) => {
      const factor = { quick: 1, standard: 2, deep: 5, exhaustive: 9 }[query.get("depth")] ?? 1;
      const extra = query.get("second_opinion") === "true" ? 4 : 0;
      const { calls_min, calls_max, ...rest } = S.estimate;
      return [200, { ...rest, calls_min: calls_min * factor + extra, calls_max: calls_max * factor + extra }];
    },
  ],
  ["GET", "/api/settings/mcp", () => [200, { ...S.mcp, clients: mcpClients(), tools: MCP_TOOLS }]],
  [
    "POST",
    "/api/runs/:id/second-opinion",
    (_, { model }) => {
      const r = run;
      r.report.second_opinion = { model, status: "running", checked: 0, agreed: 0, disagreed: 0, error: null };
      for (const c of r.claims) c.reviews = [];
      r.reviewing = true;
      // The review takes the place of the event that ended the run.
      r.events.pop();
      void play(r, [
        ...review(r, model),
        () => {
          r.reviewing = false;
          emit(r, "run_finished", { status: "done" }, "finalizer");
          settle(r, "done");
        },
      ]);
      return [202, { status: "running" }];
    },
  ],
];

function match(pattern, pathname) {
  const names = [];
  const source = pattern.replace(/:(\w+)/g, (_, name) => {
    names.push(name);
    return "([^/]+)";
  });
  const m = new RegExp(`^${source}$`).exec(pathname);
  return m && Object.fromEntries(names.map((n, i) => [n, m[i + 1]]));
}

function setState({ reset, finished, cli, ...rest }) {
  if (reset) {
    run?.streams.forEach((s) => s.end());
    run = null;
    S = fresh();
  }
  Object.assign(S, rest);
  Object.assign(S.cli, cli);
  // {} or a run config; `opinion` names a model that already gave its opinion.
  if (finished) finishedRun(finished);
  return { log: S.log };
}

const TYPES = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".woff2": "font/woff2",
};
function serveFile(res, pathname) {
  const file = path.join(WEB, path.normalize(pathname));
  const isAsset = file.startsWith(WEB + path.sep) && path.extname(file);
  const target = isAsset ? file : path.join(WEB, "index.html");
  if (!fs.existsSync(target)) {
    res.writeHead(404);
    res.end("Not found. Is the interface built? Run `pnpm build` first.");
    return;
  }
  res.writeHead(200, { "content-type": TYPES[path.extname(target)] ?? "application/octet-stream" });
  res.end(fs.readFileSync(target));
}

function stream(req, res, after) {
  res.writeHead(200, { "content-type": "text/event-stream", "cache-control": "no-cache" });
  for (const e of run.events)
    if (e.seq > after) res.write(`id: ${e.seq}\ndata: ${JSON.stringify(e)}\n\n`);
  if (SETTLED.includes(run.row.status) && !run.reviewing) {
    res.end();
    return;
  }
  const { streams } = run;
  streams.add(res);
  req.on("close", () => streams.delete(res));
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://mock");
  let raw = "";
  for await (const chunk of req) raw += chunk;
  const body = raw ? JSON.parse(raw) : {};
  const json = (status, value) => {
    res.writeHead(status, { "content-type": "application/json" });
    res.end(JSON.stringify(value));
  };

  if (url.pathname === "/__state") return json(200, setState(body));
  if (!url.pathname.startsWith("/api/")) return serveFile(res, url.pathname);
  if (req.method !== "GET") S.log.push({ method: req.method, path: url.pathname, body });
  if (run && /^\/api\/runs\/\d+\/stream$/.test(url.pathname))
    return stream(req, res, Number(url.searchParams.get("after") ?? 0));

  for (const [method, pattern, handler] of [...routes, ...(S.phase2 ? newerRoutes : [])]) {
    const params = method === req.method && match(pattern, url.pathname);
    if (params) return json(...handler(params, body, url.searchParams));
  }
  json(404, { detail: "Not Found" });
});
server.listen(PORT, "127.0.0.1", () => console.log(`mock backend on http://127.0.0.1:${PORT}`));
