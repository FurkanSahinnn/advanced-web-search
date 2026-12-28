import type {
  CliProviderStatus,
  ModelMap,
  ResearchEvent,
  SettingsOut,
  SourceOut,
} from "../lib/types";

const NO_MODELS: ModelMap = {
  planner: null,
  moderator: null,
  synthesizer: null,
  verifier: null,
  repo_planner: null,
  repo_explainer: null,
};

export function settingsWith(over: Partial<SettingsOut> = {}): SettingsOut {
  const model = "cli/claude/default";
  return {
    model_map: { ...NO_MODELS },
    weights: {
      relevance: 0.4,
      authority: 0.15,
      recency: 0.15,
      citation_impact: 0.15,
      evidence: 0.15,
    },
    require_approval: false,
    use_local_llm: true,
    keep_threshold: 0.45,
    max_subtopics: 6,
    results_per_source: 8,
    depth: "quick",
    max_research_rounds: 2,
    gap_min_sources: 3,
    query_variants: 3,
    snowball_top_k: 5,
    depth_presets: {},
    hardware: {
      total_ram_gb: 32,
      available_ram_gb: 16,
      cpu_count: 8,
      recommended_local_model: "qwen3:14b",
      options: [],
    },
    llm: {
      mode: "cli",
      active_provider: "claude",
      note: null,
      default_model: model,
      effective_models: {
        planner: model,
        moderator: model,
        synthesizer: model,
        verifier: model,
        repo_planner: model,
        repo_explainer: model,
      },
      cloud_providers: [],
      ollama_available: false,
      ollama_models: [],
    },
    providers: [],
    vault: { configured: false, unlocked: false, providers: [] },
    active_llm: { kind: "cli", provider: "claude", model: null, effort: null },
    custom_endpoint: { base_url: null, model: null, key_set: false },
    ollama_base_url: "http://localhost:11434",
    local_model: null,
    cloud_defaults: {},
    github_key_set: false,
    ...over,
  };
}

export function cliWith(
  over: Partial<CliProviderStatus> & Pick<CliProviderStatus, "id">,
): CliProviderStatus {
  return {
    label: over.id,
    state: "ready",
    version: "1.0.0",
    path: `/usr/bin/${over.id}`,
    path_source: "path",
    custom_path: null,
    config_dir: null,
    account: null,
    plan: null,
    models: [],
    limits: [],
    searched_paths: [],
    login_command: `${over.id} login`,
    install_command: `install ${over.id}`,
    error: null,
    checked_at: new Date().toISOString(),
    presets: { balanced: {}, best: {}, economical: {} },
    ...over,
  };
}

export function event(
  type: ResearchEvent["type"],
  seq = 0,
  data: Record<string, unknown> = {},
  over: Partial<ResearchEvent> = {},
): ResearchEvent {
  return { type, run_id: 1, seq, node: null, message: null, data, ...over };
}

export function sourceWith(
  over: Partial<SourceOut> & Pick<SourceOut, "id">,
): SourceOut {
  return {
    subtopic_id: null,
    canonical_id: `s${over.id}`,
    kind: "academic",
    provider: "openalex",
    title: `Source ${over.id}`,
    authors: [],
    venue: null,
    published_date: null,
    url: null,
    pdf_url: null,
    abstract: null,
    cited_by_count: null,
    is_oa: false,
    score: null,
    ...over,
  };
}
