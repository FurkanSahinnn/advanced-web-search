// Fixtures of the mock backend. Shapes follow src/lib/types.ts.

export const iso = (minutes) =>
  new Date(Date.now() + minutes * 60_000).toISOString();

const EFFORTS = ["low", "medium", "high", "xhigh", "max"];
const model = (id, label, efforts = [], default_effort = null, is_default = false) => ({
  id,
  label,
  efforts,
  default_effort,
  is_default,
});
const preset = (light, strong, check) => ({
  planner: light,
  moderator: light,
  synthesizer: strong,
  verifier: check,
  repo_planner: light,
  repo_explainer: light,
});
const limit = (id, label, used_percent, minutes) => ({
  id,
  label,
  used_percent,
  resets_at: iso(minutes),
});

const CLI = {
  claude: () => ({
    label: "Claude Code",
    version: "2.1.358",
    account: "ada@example.com",
    plan: "Max",
    models: [
      model("opus", "Opus 5.6", EFFORTS, "high", true),
      model("sonnet", "Sonnet 5.6", ["low", "medium", "high"], "medium"),
      model("haiku", "Haiku 5.5"),
    ],
    limits: [
      limit("five_hour", "Session", 38, 131),
      limit("seven_day", "Weekly", 81, 60 * 77),
    ],
    presets: {
      balanced: preset("cli/claude/sonnet#low", "cli/claude/opus#high", "cli/claude/opus#medium"),
      best: preset("cli/claude/opus#high", "cli/claude/opus#max", "cli/claude/opus#high"),
      economical: preset("cli/claude/haiku", "cli/claude/sonnet#medium", "cli/claude/haiku"),
    },
    login_command: "claude auth login",
    install_command: "curl -fsSL https://claude.ai/install.sh | bash",
  }),
  codex: () => ({
    label: "Codex",
    version: "0.180.0",
    account: "ada@example.com",
    plan: "ChatGPT Plus",
    models: [
      model("gpt-6", "GPT-6", ["low", "medium", "high", "xhigh"], "medium", true),
      model("gpt-6-luna", "GPT-6 Luna", ["low", "medium"], "low"),
    ],
    limits: [
      limit("five_hour", "5 hours", 12, 204),
      limit("seven_day", "7 days", 45, 60 * 100),
    ],
    presets: {
      balanced: preset("cli/codex/gpt-6-luna#low", "cli/codex/gpt-6#high", "cli/codex/gpt-6#medium"),
      best: preset("cli/codex/gpt-6#high", "cli/codex/gpt-6#xhigh", "cli/codex/gpt-6#high"),
      economical: preset("cli/codex/gpt-6-luna#low", "cli/codex/gpt-6-luna#medium", "cli/codex/gpt-6-luna#low"),
    },
    login_command: "codex login",
    install_command: "npm install -g @openai/codex",
  }),
  opencode: () => ({
    label: "OpenCode",
    version: "2.6.7",
    account: null,
    plan: null,
    models: [
      model("anthropic/claude-sonnet-5-6", "Claude Sonnet 5.6", ["high", "max"], null, true),
      model("openai/gpt-6", "GPT-6", ["low", "high"]),
    ],
    limits: [],
    presets: {},
    login_command: "opencode auth login",
    install_command: "npm install -g opencode-ai",
  }),
};
export const CLI_IDS = Object.keys(CLI);

/** One CLI as the backend reports it in the given state. */
export function cliStatus(id, state, custom = {}) {
  const works = state === "ready" || state === "limit_reached";
  const found = works || state === "signed_out" || state === "error";
  const full = CLI[id]();
  if (state === "limit_reached" && full.limits[0]) full.limits[0].used_percent = 100;
  return {
    id,
    state,
    path: found ? `/home/ada/.local/bin/${id}` : null,
    path_source: found ? "known" : null,
    custom_path: null,
    config_dir: null,
    searched_paths:
      state === "unreachable"
        ? []
        : [`/home/ada/.local/bin/${id}`, `/usr/local/bin/${id}`],
    error: state === "error" ? `${id} --version exited with code 1` : null,
    checked_at: state === "checking" ? null : iso(-2),
    ...full,
    ...(works ? {} : { account: null, plan: null, models: [], limits: [] }),
    ...(found ? {} : { version: null }),
    ...custom,
  };
}

export const CLOUD_DEFAULTS = {
  anthropic: "anthropic/claude-haiku-5-5",
  openai: "openai/gpt-6-luna",
  gemini: "gemini/gemini-3.8-flash",
  groq: "groq/openai/gpt-oss-120b",
  deepseek: "deepseek/deepseek-flash",
  openrouter: "openrouter/anthropic/claude-haiku-5.5",
};

// [name, kind, available, requires a key]
export const SEARCH_PROVIDERS = [
  ["openalex", "academic", true, false],
  ["arxiv", "academic", true, false],
  ["pubmed", "academic", true, false],
  ["semanticscholar", "academic", true, false],
  ["europepmc", "academic", true, false],
  ["crossref", "academic", true, false],
  ["core", "academic", false, true],
  ["duckduckgo", "web", true, false],
  ["tavily", "web", false, true],
  ["searxng", "web", false, false],
];

// ----- One finished piece of research -----

export const QUESTION = "Does semaglutide lower cardiovascular risk?";

const subtopic = (id, question) => ({
  id,
  parent_id: null,
  question,
  perspective: null,
  rationale: null,
  depth: 0,
  ord: id,
  approved: true,
  status: "done",
  children: [],
});
export const SUBTOPICS = [
  subtopic(1, "What do the large outcome trials show?"),
  subtopic(2, "Which patients benefit the most?"),
  subtopic(3, "Which side effects matter?"),
];

const integrity = (status = null, checked = true) => ({
  status,
  notice_url: status ? "https://example.org/notice" : null,
  checked,
});
const source = (id, title, over = {}) => ({
  id,
  subtopic_id: 1,
  canonical_id: `doi:10.1000/${id}`,
  kind: "academic",
  provider: "openalex",
  title,
  authors: ["A. Lovelace", "G. Hopper"],
  venue: "Journal of Examples",
  published_date: "2025-11-11",
  url: `https://example.org/${id}`,
  pdf_url: null,
  abstract: "",
  cited_by_count: 120,
  is_oa: true,
  integrity: integrity(),
  score: {
    relevance: 0.9,
    authority: 0.95,
    recency: 0.7,
    citation_impact: 0.9,
    evidence: 1,
    final_score: 0.88,
    match_score: 90 - id * 4,
    evidence_type: "rct",
    kept: true,
    why_kept: "On topic, randomised trial",
    supporting_quote: "",
    detail: {},
  },
  ...over,
});
export const SOURCES = [
  source(1, "Semaglutide and cardiovascular outcomes in obesity without diabetes"),
  source(2, "GLP-1 receptor agonists and heart failure: a pooled analysis", {
    integrity: integrity("retracted"),
  }),
  source(3, "Long-term safety of incretin therapies", {
    integrity: integrity("corrected"),
  }),
  source(4, "Who benefits from GLP-1 treatment? A subgroup analysis", {
    integrity: integrity(null, false),
  }),
  source(5, "What to know about weight-loss drugs", {
    kind: "web",
    provider: "duckduckgo",
    canonical_id: "https://example.org/5",
    integrity: integrity(null, false),
  }),
];

export const REPORT_TEXT = `# Semaglutide and cardiovascular risk

Large trials found **fewer major cardiovascular events** with semaglutide than with placebo [1]. A pooled analysis reports fewer hospital stays for heart failure [2].

## Who benefits

The effect was seen with and without diabetes [1], and was largest in people with established disease [4].

## Side effects

Stomach and bowel complaints were the most common reason to stop treatment [3].
`;

export const REPORT = {
  id: 1,
  run_id: 70,
  markdown: REPORT_TEXT,
  language: "en",
  ord: 0,
  consensus_summary: "Trials agree on fewer major events in people at high risk.",
  disagreements: null,
  comprehensiveness: 0.82,
  certainty: 0.75,
  references: [1, 2, 3, 4],
  grounding: {
    supported: 3,
    partial: 1,
    unsupported: 1,
    unverifiable: 0,
    graded: 5,
    grounded: 4,
    share: 0.8,
  },
  quality: null,
  second_opinion: null,
  created_at: iso(-3),
};

const claim = (id, text, source_id, support) => ({
  id,
  subtopic_id: 1,
  text,
  status: support,
  citations: [
    {
      id,
      source_id,
      stance: "supporting",
      supporting_quote: "",
      verified: true,
      dead_link: false,
      support,
      support_score: 0.9,
    },
  ],
  reviews: [],
});
export const CLAIMS = [
  claim(1, "Semaglutide lowered the rate of major cardiovascular events compared with placebo.", 1, "supported"),
  claim(2, "GLP-1 drugs reduce hospital stays for heart failure.", 2, "supported"),
  claim(3, "The effect does not depend on having diabetes.", 1, "supported"),
  claim(4, "The benefit is largest in people with established cardiovascular disease.", 4, "partial"),
  claim(5, "Stomach and bowel complaints are the most common reason to stop treatment.", 3, "unsupported"),
];

/** claim id -> what the second model says about it. */
export const REVIEWS = {
  1: ["supported", "The abstract reports a lower event rate and names the comparator."],
  2: ["unsupported", "The excerpt covers one drug and one trial; it does not report hospital stays for the whole class."],
  3: ["supported", "The trial enrolled people without diabetes and still found the effect."],
  4: ["partial", "The subgroup result points this way, but the interaction was not significant."],
  5: ["unsupported", "The excerpt lists side effects without giving the reasons for stopping."],
};
