// TS mirrors of backend/advanced_web_search/models/schemas.py DTOs.

export type EvidenceType =
  | "meta_analysis"
  | "systematic_review"
  | "rct"
  | "peer_reviewed"
  | "preprint"
  | "dataset"
  | "reputable_news"
  | "blog"
  | "unknown";

export interface ScoreWeights {
  relevance: number;
  authority: number;
  recency: number;
  citation_impact: number;
  evidence: number;
}

export interface ScoreBreakdown {
  relevance: number;
  authority: number;
  recency: number;
  citation_impact: number;
  evidence: number;
  final_score: number;
  match_score: number;
  evidence_type: EvidenceType;
  kept: boolean;
  why_kept: string;
  supporting_quote: string;
  detail: Record<string, unknown>;
}

export interface SubtopicOut {
  id: number;
  parent_id: number | null;
  question: string;
  perspective: string | null;
  rationale: string | null;
  depth: number;
  ord: number;
  approved: boolean;
  status: string;
  children: SubtopicOut[];
}

export interface ProjectOut {
  id: number;
  title: string;
  root_query: string;
  language: string;
  report_languages: string[];
  status: string;
  created_at: string;
  updated_at: string;
}

export interface SourceOut {
  id: number;
  subtopic_id: number | null;
  canonical_id: string;
  kind: string; // web | academic | preprint | ...
  provider: string | null;
  title: string | null;
  authors: string[];
  venue: string | null;
  published_date: string | null;
  url: string | null;
  pdf_url: string | null;
  abstract: string | null;
  cited_by_count: number | null;
  is_oa: boolean;
  score: ScoreBreakdown | null;
  // Absent from a backend that does not look for retractions.
  integrity?: SourceIntegrity | null;
}

export type IntegrityStatus = "retracted" | "corrected" | "concern";

// `status: null` means no notice was found, and only when `checked` is true.
export interface SourceIntegrity {
  status: IntegrityStatus | null;
  notice_url: string | null;
  checked: boolean;
}

export type CitationVerdict =
  | "supported"
  | "partial"
  | "unsupported"
  | "unverifiable";

export interface CitationOut {
  id: number;
  source_id: number;
  stance: string; // supporting | refuting | neutral
  supporting_quote: string | null;
  verified: boolean; // link liveness (NOT entailment)
  dead_link: boolean;
  // Claim<->source entailment verdict; null until verified.
  support?: CitationVerdict | string | null;
  support_score?: number | null;
}

export interface ClaimOut {
  id: number;
  subtopic_id: number | null;
  text: string;
  status: string; // supported | disputed | ...
  citations: CitationOut[];
  // What other models said about the claim. Absent for older backends.
  reviews?: ClaimReview[];
}

export interface ClaimReview {
  model: string;
  verdict: CitationVerdict;
  rationale: string | null;
  created_at?: string;
}

// `checked` counts the claims the reviewer could judge. Of those, the ones the
// first check could not judge are neither agreed nor disagreed.
export interface SecondOpinion {
  model: string;
  status: "running" | "done" | "error";
  checked: number;
  agreed: number;
  disagreed: number;
  error: string | null;
}

// Post-verification entailment breakdown: claims counted by their best citation
// verdict. `grounded` = supported|partial; `share` is also written onto certainty.
export interface ReportGrounding {
  supported: number;
  partial: number;
  unsupported: number;
  unverifiable: number;
  graded: number;
  grounded: number;
  share: number;
}

// Reference-free, post-verification quality scorecard (RAG-triad / RACE-FACT).
// A self-assessment, not a certification. All metrics are 0..1.
export interface ReportQuality {
  groundedness: number;
  citation_precision: number;
  citation_coverage: number;
  answer_relevance: number | null;
  source_diversity: number;
  reranker_degraded: boolean;
  // answer_relevance could not be computed (no embedder); the UI shows it as N/A
  // and it is excluded from `overall`.
  embeddings_degraded?: boolean;
  overall: number;
}

export interface ReportOut {
  id: number;
  run_id: number;
  markdown: string;
  language: string;
  ord?: number;
  consensus_summary: string | null;
  // Where the sources conflict / are uncertain (counterpart to consensus).
  // Empty/absent for older runs or when nothing notable was surfaced.
  disagreements?: string | null;
  comprehensiveness: number | null;
  certainty: number | null;
  // Source ids in [n] citation order (index 0 == inline marker [1]). Lets the
  // UI resolve a citation marker to the exact source. Empty for older runs.
  references?: number[];
  // Per-verdict claim-grounding breakdown (post-verification). Absent for older
  // runs or before the verifier has run.
  grounding?: ReportGrounding | null;
  // Reference-free quality scorecard (post-verification). Absent for older runs
  // or before the verifier has run.
  quality?: ReportQuality | null;
  second_opinion?: SecondOpinion | null;
  created_at: string;
}

// One grounded follow-up answer over a run's own sources (Ask-the-Report).
export interface AskAnswer {
  id: number;
  question: string;
  answer: string;
  // Source ids in [n] order (index 0 == inline marker [1]). Empty when ungrounded.
  references: number[];
  // False when no relevant source text was found (the answer says so).
  grounded: boolean;
  created_at?: string | null;
}

export type RunState =
  | "created"
  | "running"
  | "awaiting_approval"
  | "paused"
  | "done"
  | "error"
  | "cancelled";

export type PauseReason =
  | "auth"
  | "rate_limit"
  | "not_installed"
  | "unavailable"
  | "interrupted";

export interface RunOut {
  id: number;
  project_id: number;
  thread_id: string;
  status: RunState;
  // Why a paused run stopped and, for a usage limit, when it can go on (ISO UTC).
  pause_reason?: PauseReason | null;
  pause_message?: string | null;
  pause_provider?: string | null;
  resume_at?: string | null;
  // The settings this run was started with (depth, weights, report languages…).
  config?: Record<string, unknown> | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
  // Accumulated LLM accounting for the run (0 for older rows / local Ollama).
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  llm_calls: number;
}

export interface RunQueryOut {
  id: number;
  subtopic_id: number | null;
  round: number;
  query: string;
  hits: number;
  created_at?: string | null;
}

// ----- Settings / hardware / LLM status -----

export interface ModelMap {
  planner: string | null;
  moderator: string | null;
  synthesizer: string | null;
  verifier: string | null;
  repo_planner: string | null;
  repo_explainer: string | null;
}

export interface LocalModelOption {
  model: string;
  label: string;
  min_ram_gb: number;
  fits: boolean;
}

export interface HardwareInfo {
  total_ram_gb: number;
  available_ram_gb: number;
  cpu_count: number;
  recommended_local_model: string;
  options: LocalModelOption[];
}

export type ProviderKind = "cloud" | "local" | "web" | "academic";

export interface ProviderStatus {
  name: string;
  kind: ProviderKind;
  available: boolean;
  requires_key: boolean;
  note: string | null;
  key_set?: boolean;
  key_source?: string | null; // "vault" | "env"
  key_hint?: string | null; // last 4 chars when knowable
}

export type LLMMode = "cloud" | "local" | "none" | "custom" | "cli";

// Why the default model cannot be used (mode "none"), or, with `auto`, that a
// lesser backend is in use because the stored cloud keys are locked.
export type LLMStatusNote =
  | "vault_locked"
  | "no_key"
  | "endpoint_not_configured"
  | "ollama_unavailable";

export type LLMErrorKind =
  | "auth"
  | "rate_limit"
  | "timeout"
  | "not_installed"
  | "unavailable"
  | "bad_request"
  | "server"
  | "unknown";

export interface LLMStatus {
  mode: LLMMode;
  active_provider: string | null;
  note: LLMStatusNote | null;
  // Used by every role that has no override of its own.
  default_model: string | null;
  effective_models: ModelMap;
  cloud_providers: string[];
  ollama_available: boolean;
  ollama_models: string[];
}

export type SearchDepth = "quick" | "standard" | "deep" | "exhaustive";

export type ExportFormat = "bibtex" | "ris" | "csl" | "markdown" | "html";

export interface DepthPreset {
  max_subtopics: number;
  results_per_source: number;
  max_sources_per_subtopic: number;
  max_research_rounds: number;
  snowball: boolean;
  snowball_top_k: number;
  bilingual: boolean;
  recursion_depth: number;
}

export interface VaultStatus {
  configured: boolean;
  unlocked: boolean;
  providers: string[]; // cloud provider names with a stored key
}

export type ActiveLLMKind = "auto" | "cloud" | "ollama" | "custom" | "cli";

export interface ActiveLLM {
  kind: ActiveLLMKind;
  // Cloud provider name, or the CLI id when kind is "cli".
  provider: string | null;
  model: string | null; // null = the backend's default model
  effort: string | null; // "cli" only
}

// ----- Agent CLIs installed on this computer -----

export type CliId = "claude" | "codex" | "opencode";

export type CliState =
  | "checking"
  | "not_installed"
  | "signed_out"
  | "ready"
  | "limit_reached"
  | "error"
  | "unreachable";

export interface CliModelInfo {
  id: string; // the CLI's own model name, without the "cli/..." prefix
  label: string;
  efforts: string[];
  default_effort: string | null;
  is_default: boolean;
}

export interface CliLimit {
  id: string;
  label: string;
  used_percent: number;
  resets_at: string | null; // ISO UTC
}

export type CliPresetName = "balanced" | "best" | "economical";

export interface CliProviderStatus {
  id: CliId;
  label: string;
  state: CliState;
  version: string | null;
  path: string | null;
  path_source: "custom" | "known" | "path" | null;
  custom_path: string | null;
  config_dir: string | null;
  account: string | null;
  plan: string | null;
  models: CliModelInfo[];
  limits: CliLimit[];
  searched_paths: string[];
  login_command: string;
  install_command: string;
  error: string | null;
  checked_at: string | null;
  // Full model ids ("cli/<id>/<model>#<effort>") per role.
  presets: Record<CliPresetName, Partial<Record<keyof ModelMap, string>>>;
}

// PATCH /settings/cli-providers/{id}; null clears.
export interface CliProviderUpdate {
  path?: string | null;
  config_dir?: string | null;
}

// POST /settings/cli-providers/{id}/test
export interface CliTestRequest {
  model?: string | null;
  effort?: string | null;
}

export interface CustomEndpoint {
  base_url: string | null;
  model: string | null;
  key_set: boolean;
}

export interface SettingsOut {
  // The saved per-role overrides only (null = inherit). What each role really
  // uses is in llm.effective_models.
  model_map: ModelMap;
  weights: ScoreWeights;
  require_approval: boolean;
  use_local_llm: boolean;
  keep_threshold: number;
  max_subtopics: number;
  results_per_source: number;
  depth: string;
  max_research_rounds: number;
  gap_min_sources: number;
  query_variants: number;
  snowball_top_k: number;
  depth_presets: Record<string, DepthPreset>;
  hardware: HardwareInfo;
  llm: LLMStatus;
  providers: ProviderStatus[];
  vault: VaultStatus;
  active_llm: ActiveLLM;
  custom_endpoint: CustomEndpoint;
  ollama_base_url: string;
  local_model: string | null;
  cloud_defaults: Record<string, string>;
  // Whether a GitHub token (vault or env) is available for repo discovery.
  github_key_set: boolean;
}

export interface TestLLMResult {
  ok: boolean;
  provider: string | null;
  model: string | null;
  latency_ms: number;
  sample: string;
  error: string | null;
  kind?: LLMErrorKind | null;
}

// Result of a live credential / endpoint probe (Verify / Test buttons).
export interface ProbeResult {
  ok: boolean;
  latency_ms: number;
  sample: string;
  error: string | null;
  kind?: LLMErrorKind | null;
}

// Vault mutation result ({ok, error}) — shared by setup/unlock/change/etc.
export interface VaultResult {
  ok: boolean;
  error?: string | null;
  // Stored keys that can no longer be decrypted (unlock / change password).
  corrupt_entries?: string[];
}

export interface SetKeyResult {
  ok: boolean;
  stored: boolean;
  validation: ProbeResult | null;
  error: string | null;
}

// PATCH /settings. Absent = unchanged; null = clear / back to the default.
// The same goes for each role inside model_map.
export interface SettingsUpdate {
  model_map?: Partial<ModelMap> | null;
  weights?: ScoreWeights | null;
  require_approval?: boolean | null;
  use_local_llm?: boolean | null;
  keep_threshold?: number | null;
  max_subtopics?: number | null;
  results_per_source?: number | null;
  depth?: SearchDepth | null;
  max_research_rounds?: number | null;
  gap_min_sources?: number | null;
  query_variants?: number | null;
  snowball_top_k?: number | null;
  active_llm?: ActiveLLM | null;
  ollama_base_url?: string | null;
  local_model?: string | null;
  custom_base_url?: string | null;
  custom_model?: string | null;
}

// ----- Endpoints an older backend does not have -----

// GET /estimate
export interface UsageEstimate {
  calls_min: number;
  calls_max: number;
  tokens_min: number | null;
  tokens_max: number | null;
  basis: "history" | "preset";
  runs_considered: number;
}

export interface EstimateQuery {
  depth: SearchDepth;
  languages: number;
  secondOpinion: boolean;
  runId?: number;
}

// GET /settings/mcp
export interface McpClient {
  id: CliId;
  label: string;
  command: string | null;
  config_snippet: string | null;
  config_path_hint: string | null;
}

export interface McpInfo {
  available: boolean;
  reason: string | null;
  clients: McpClient[];
  tools: { name: string; description: string }[];
}

// GET /version
export interface VersionInfo {
  current: string;
}

// POST /version/check
export interface VersionCheck extends VersionInfo {
  latest: string | null;
  update_available: boolean;
  url: string | null;
  error: string | null;
}

// ----- Request bodies -----

/** Where and when to look for sources; empty lists and nulls do not restrict. */
export interface ResearchScope {
  kinds: ("web" | "academic")[];
  include_domains: string[];
  exclude_domains: string[];
  since: string | null; // YYYY-MM-DD
  until: string | null;
}

export interface ProjectCreate {
  query: string;
  title?: string;
  language?: string;
  report_languages?: string[];
  weights?: ScoreWeights;
  require_approval?: boolean;
  depth?: SearchDepth;
  scope?: ResearchScope;
  second_opinion?: { enabled: boolean; model: string | null };
}

export interface SubtopicEdit {
  id: number; // < 0 => newly added
  parent_id: number | null;
  question: string;
  perspective: string | null;
  keep: boolean;
}

export interface ApprovalDecision {
  approved_subtopics: SubtopicEdit[];
  extra_instructions?: string;
}

// ----- SSE events -----

export type EventType =
  | "run_started"
  | "status"
  | "node_started"
  | "node_finished"
  | "plan"
  | "subtopic"
  | "awaiting_approval"
  | "source_found"
  | "source_scored"
  | "query"
  | "claim"
  | "citation_verified"
  | "token"
  | "report"
  | "report_grounding"
  | "report_quality"
  | "run_cost"
  | "run_finished"
  | "error"
  | "log"
  | "run_paused"
  | "llm_warning"
  | "report_reset"
  | "second_opinion_started"
  | "claim_review"
  | "second_opinion_finished"
  // GitHub repo-discovery frames (run_id slot carries search_id):
  | "repo_found"
  | "repo_scored"
  | "repo_card"
  | "repo_comparison"
  | "rate_limit"
  | "repo_finished";

export type RepoNodeName =
  | "planner"
  | "discovery"
  | "enrich"
  | "ranker"
  | "explainer"
  | "comparator"
  | "finalizer";

export type NodeName =
  | "planner"
  | "moderator"
  | "approval"
  | "researcher"
  | "ranker"
  | "synthesizer"
  | "verifier"
  | "finalizer";

// Payloads (`ResearchEvent.data`) of the events around model failures.
export interface RunPausedData {
  reason: PauseReason;
  message: string;
  provider: string | null;
  resume_at: string | null;
}

// What a run can warn about besides a failed model call.
export type LLMWarningKind =
  | LLMErrorKind
  | "budget"
  | "embeddings"
  | "reranker"
  | "scope"
  | "retracted";

export interface LLMWarningData {
  kind: LLMWarningKind;
  message: string;
  provider: string;
}

// The client discards the report text streamed so far for this language.
export interface ReportResetData {
  language: string;
}

// `error` event. Everything but the message is absent for non-model failures
// and when an already failed run is reopened.
export interface RunErrorData {
  message: string | null;
  kind?: LLMErrorKind;
  provider?: string;
  resets_at?: string | null;
}

// POST /runs/{id}/resume
export interface ResumeRequest {
  active_llm?: ActiveLLM | null;
}

export interface ResearchEvent {
  type: EventType;
  run_id: number;
  seq: number;
  node?: string | null;
  message?: string | null;
  // The shape depends on the type; readers check what they use.
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  data: Record<string, any>;
}

// Detailed project response from GET /api/projects/{id}
export interface ProjectDetail {
  project: ProjectOut;
  latest_run: RunOut | null;
  subtopics: SubtopicOut[];
  report: ReportOut | null;
  reports: ReportOut[];
  sources: SourceOut[];
  claims: ClaimOut[];
  queries?: RunQueryOut[];
  asks?: AskAnswer[];
}

export interface CreateProjectResponse {
  project: ProjectOut;
  run: RunOut;
}

export interface HealthResponse {
  status: string;
  version: string;
}

// ----- GitHub repo discovery -----

export type RepoMode = "search" | "trending";

export interface RepoCardOut {
  id: number;
  full_name: string;
  url: string;
  description: string | null;
  stars: number;
  forks: number;
  open_issues: number;
  language: string | null;
  topics: string[];
  license: string | null;
  pushed_at: string | null;
  created_at_gh: string | null;
  momentum: number | null;
  readme_excerpt: string | null;
  ai_summary: string | null;
  ai_problem: string | null;
  ai_how: string | null;
  ai_when: string | null;
  ai_maturity: string | null;
  why_relevant: string | null;
  // Per-signal score breakdown (relevance/popularity/momentum/activity/health + final).
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  score: Record<string, any>;
  ord: number;
}

export interface RepoComparison {
  summary?: string;
  recommendation?: string;
  best?: string | null;
}

export interface RepoSearchOut {
  id: number;
  mode: RepoMode;
  query: string | null;
  intent: string | null;
  filters: RepoFilters;
  ui_language: string;
  status: string;
  error: string | null;
  run_id: number | null;
  comparison: RepoComparison | null;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  llm_calls: number;
  created_at: string | null;
}

export interface RepoSearchDetail extends RepoSearchOut {
  cards: RepoCardOut[];
}

export interface RepoFilters {
  language?: string;
  min_stars?: number;
  license?: string;
  pushed_after?: string;
  created_after?: string;
  topics?: string[];
  hide_forks?: boolean;
  hide_archived?: boolean;
}

export interface RepoSearchCreate {
  mode: RepoMode;
  query?: string | null;
  ui_language: string;
  filters?: RepoFilters;
  depth?: string;
}

export interface CreateRepoSearchResponse {
  search: RepoSearchOut;
}

export interface RepoCollectionItemOut {
  id: number;
  full_name: string;
  url: string | null;
  note: string | null;
  added_at: string | null;
}

export interface RepoCollectionOut {
  id: number;
  name: string;
  created_at: string | null;
  item_count: number;
  items: RepoCollectionItemOut[];
}
