"""
Pydantic DTOs shared across the API, the graph, and the persistence layer.

Naming convention:
  * `*Create` / `*Update`  -> request bodies
  * `*Out`                 -> response bodies (serialized DB rows)
  * plain names            -> internal value objects passed through the graph
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..config import AGENT_ROLES, CLOUD_DEFAULTS
from ..llm.model_ids import CLI_PROVIDERS, is_cli, parse_cli

SearchDepth = Literal["quick", "standard", "deep", "exhaustive"]
RepoDepth = Literal["quick", "standard", "deep"]

# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

EvidenceType = Literal[
    "meta_analysis", "systematic_review", "rct", "peer_reviewed",
    "preprint", "dataset", "reputable_news", "blog", "unknown",
]


class ScoreWeights(BaseModel):
    relevance: float = 0.40
    authority: float = 0.15
    recency: float = 0.15
    citation_impact: float = 0.15
    evidence: float = 0.15

    def normalized(self) -> "ScoreWeights":
        total = (self.relevance + self.authority + self.recency
                 + self.citation_impact + self.evidence) or 1.0
        return ScoreWeights(
            relevance=self.relevance / total,
            authority=self.authority / total,
            recency=self.recency / total,
            citation_impact=self.citation_impact / total,
            evidence=self.evidence / total,
        )


class ScoreBreakdown(BaseModel):
    relevance: float = 0.0
    authority: float = 0.0
    recency: float = 0.0
    citation_impact: float = 0.0
    evidence: float = 0.0
    final_score: float = 0.0
    match_score: int = 0
    evidence_type: EvidenceType = "unknown"
    kept: bool = True
    why_kept: str = ""
    supporting_quote: str = ""
    detail: dict[str, Any] = Field(default_factory=dict)


# --------------------------------------------------------------------------- #
# Projects / subtopics
# --------------------------------------------------------------------------- #

_DOMAIN = re.compile(r"(?=.{1,253}$)(?:[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9])?\.)*[a-z0-9-]{2,63}")


class ResearchScope(BaseModel):
    """Where and when to look for sources. Empty = no restriction."""
    include_domains: list[str] = Field(default_factory=list, max_length=50)
    exclude_domains: list[str] = Field(default_factory=list, max_length=50)
    since: Optional[date] = None
    until: Optional[date] = None
    kinds: list[Literal["web", "academic"]] = Field(default_factory=list)

    @field_validator("include_domains", "exclude_domains")
    @classmethod
    def _clean_domains(cls, value: list[str]) -> list[str]:
        out: list[str] = []
        for raw in value:
            # People paste addresses: https://www.example.com/page -> example.com
            host = raw.strip().lower().partition("://")[2] or raw.strip().lower()
            host = re.split(r"[/?#]", host, maxsplit=1)[0].partition(":")[0]
            host = host.removeprefix("*.").removeprefix("www.").strip(".")
            try:
                host = host.encode("idna").decode("ascii")
            except UnicodeError:
                pass  # rejected below
            if not _DOMAIN.fullmatch(host):
                raise ValueError(f"{raw!r} is not a domain name")
            if host not in out:
                out.append(host)
        return out

    @model_validator(mode="after")
    def _check(self) -> "ResearchScope":
        if self.since and self.until and self.since > self.until:
            raise ValueError("since must not be after until")
        if both := set(self.include_domains) & set(self.exclude_domains):
            raise ValueError(f"both included and excluded: {', '.join(sorted(both))}")
        return self


def _check_model_id(value: Optional[str]) -> Optional[str]:
    value = (value or "").strip() or None
    if value and ("/" not in value or (is_cli(value) and parse_cli(value) is None)):
        raise ValueError(f"{value!r} is not a full model id")
    return value


class SecondOpinionOptions(BaseModel):
    """Have another model judge the claims again. Without a ``model`` a usable one of
    another vendor than the writer is chosen when it is needed."""
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    model: Optional[str] = Field(default=None, max_length=200)

    _check = field_validator("model")(_check_model_id)


class RunOptions(BaseModel):
    """Settings of one run. What is absent comes from the saved settings."""
    report_languages: Optional[list[str]] = None  # report output langs (menu: auto + supported)
    depth: Optional[SearchDepth] = None
    weights: Optional[ScoreWeights] = None
    require_approval: Optional[bool] = None
    max_subtopics: Optional[int] = Field(default=None, ge=1, le=40)
    results_per_source: Optional[int] = Field(default=None, ge=1, le=50)
    max_sources_per_subtopic: Optional[int] = Field(default=None, ge=1, le=100)
    max_research_rounds: Optional[int] = Field(default=None, ge=1, le=8)
    keep_threshold: Optional[float] = Field(default=None, ge=0, le=1)
    gap_min_sources: Optional[int] = Field(default=None, ge=1, le=50)
    query_variants: Optional[int] = Field(default=None, ge=1, le=8)
    snowball: Optional[bool] = None
    snowball_top_k: Optional[int] = Field(default=None, ge=0, le=50)
    bilingual: Optional[bool] = None
    scope: Optional[ResearchScope] = None
    active_llm: Optional["ActiveLLM"] = None      # use another backend for this run only
    second_opinion: Optional["SecondOpinionOptions"] = None

    @field_validator("weights")
    @classmethod
    def _check_weights(cls, value: Optional[ScoreWeights]) -> Optional[ScoreWeights]:
        if value is not None:
            parts = list(value.model_dump().values())
            if not all(0 <= w < float("inf") for w in parts) or not sum(parts):
                raise ValueError("weights must be zero or more, and not all zero")
        return value


class ProjectCreate(RunOptions):
    query: str = Field(min_length=3, description="The root research question.")
    title: Optional[str] = None
    language: str = "auto"  # 'auto' | 'tr' | 'en' | ... (search hint)


class SubtopicOut(BaseModel):
    id: int
    parent_id: Optional[int] = None
    question: str
    perspective: Optional[str] = None
    rationale: Optional[str] = None
    depth: int = 0
    ord: int = 0
    approved: bool = False
    status: str = "pending"
    children: list["SubtopicOut"] = Field(default_factory=list)


class ProjectOut(BaseModel):
    id: int
    title: str
    root_query: str
    language: str
    report_languages: list[str] = Field(default_factory=list)
    status: str
    created_at: str
    updated_at: str


# --------------------------------------------------------------------------- #
# Sources / scores / citations / report
# --------------------------------------------------------------------------- #

class SourceIntegrity(BaseModel):
    """Whether the publisher retracted or corrected a work. ``checked`` false, or a null
    status, means "not known", never "fine"."""
    status: Optional[Literal["retracted", "corrected", "concern"]] = None
    notice_url: Optional[str] = None
    checked: bool = False


class SourceOut(BaseModel):
    id: int
    subtopic_id: Optional[int] = None
    canonical_id: str
    kind: str = "web"
    provider: Optional[str] = None
    title: Optional[str] = None
    authors: list[str] = Field(default_factory=list)
    venue: Optional[str] = None
    published_date: Optional[str] = None
    url: Optional[str] = None
    pdf_url: Optional[str] = None
    abstract: Optional[str] = None
    cited_by_count: Optional[int] = None
    is_oa: bool = False
    integrity: SourceIntegrity = Field(default_factory=SourceIntegrity)
    score: Optional[ScoreBreakdown] = None


class ClaimOut(BaseModel):
    id: int
    subtopic_id: Optional[int] = None
    text: str
    status: str = "supported"
    citations: list["CitationOut"] = Field(default_factory=list)
    reviews: list["ClaimReview"] = Field(default_factory=list)  # second opinions


Verdict = Literal["supported", "partial", "unsupported", "unverifiable"]


class ClaimReview(BaseModel):
    """What another model says about a claim. It does not replace the verifier's verdict."""
    model: str
    verdict: Verdict
    rationale: str = ""
    created_at: str = ""


class CitationOut(BaseModel):
    id: int
    source_id: int
    stance: str = "supporting"
    supporting_quote: Optional[str] = None
    verified: bool = False          # link liveness (NOT entailment)
    dead_link: bool = False
    # Claim<->source entailment verdict: supported | partial | unsupported |
    # unverifiable. None when the citation has not been verified.
    support: Optional[str] = None
    support_score: Optional[float] = None


class ReportGrounding(BaseModel):
    """Post-verification entailment breakdown of the report's claims.

    Counts claims by their BEST citation verdict; `grounded` = supported|partial,
    `graded` = claims with any checked citation, `share` = grounded / graded
    (which the verifier also writes onto `certainty`).
    """
    supported: int = 0
    partial: int = 0
    unsupported: int = 0
    unverifiable: int = 0
    graded: int = 0
    grounded: int = 0
    share: float = 0.0


class ReportQuality(BaseModel):
    """Reference-free, post-verification quality scorecard for a run.

    A glanceable SELF-assessment (not a certification), mostly arithmetic over
    artifacts the run already produced:
      groundedness        share of claims their cited sources entail
      citation_precision  kept sources actually cited / kept sources
      citation_coverage   claims carrying >=1 citation / claims
      answer_relevance    cosine(report, root question), null when not measured
      source_diversity    unique domains / kept sources
      reranker_degraded   the relevance ranking collapsed to source order
      embeddings_degraded answer_relevance couldn't be computed (no embedder)
      overall             mean of the 0-1 metrics (penalized if degraded)
    """
    groundedness: float = 0.0
    citation_precision: float = 0.0
    citation_coverage: float = 0.0
    answer_relevance: Optional[float] = None
    source_diversity: float = 0.0
    reranker_degraded: bool = False
    embeddings_degraded: bool = False
    overall: float = 0.0

    @model_validator(mode="after")
    def _not_measured(self) -> "ReportQuality":
        if self.embeddings_degraded:
            self.answer_relevance = None  # stored as 0 by earlier versions
        return self


class SecondOpinion(BaseModel):
    """The latest second opinion on a report. ``checked`` claims got a verdict; those
    whose first or second verdict is "unverifiable" neither agree nor disagree."""
    model: str
    status: Literal["running", "done", "error"]
    checked: int = 0
    agreed: int = 0
    disagreed: int = 0
    error: Optional[str] = None


class SecondOpinionRequest(BaseModel):
    model: Optional[str] = Field(default=None, max_length=200)  # null = choose one

    _check = field_validator("model")(_check_model_id)


class ReportOut(BaseModel):
    id: int
    run_id: int
    markdown: str
    language: str = "en"
    ord: int = 0
    consensus_summary: Optional[str] = None
    # Where the sources conflict / are uncertain — the counterpart to the
    # consensus summary. Empty/None when nothing notable was surfaced.
    disagreements: Optional[str] = None
    comprehensiveness: Optional[float] = None
    certainty: Optional[float] = None
    # Source ids in [n] citation order (index+1 == the inline [n] marker). Lets a
    # client resolve a citation marker to the exact source. Empty for older runs.
    references: list[int] = Field(default_factory=list)
    # Per-verdict claim-grounding breakdown, set after verification. None for
    # older runs / before the verifier has run.
    grounding: Optional[ReportGrounding] = None
    # Reference-free quality scorecard, set after verification. None for older
    # runs / before the verifier has run.
    quality: Optional[ReportQuality] = None
    second_opinion: Optional[SecondOpinion] = None
    created_at: str


class RunOut(BaseModel):
    id: int
    project_id: int
    thread_id: str
    status: str  # created | running | awaiting_approval | paused | done | error | cancelled
    # Set while paused: auth | rate_limit | not_installed | unavailable | interrupted.
    pause_reason: Optional[str] = None
    pause_message: Optional[str] = None
    pause_provider: Optional[str] = None
    resume_at: Optional[str] = None  # when a usage limit resets (ISO UTC)
    config: Optional[dict[str, Any]] = None
    error: Optional[str] = None
    started_at: str
    finished_at: Optional[str] = None
    # Accumulated LLM accounting for the run (0 for older rows / local Ollama).
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0


class UsageEstimate(BaseModel):
    calls_min: int
    calls_max: int
    tokens_min: Optional[int] = None  # null: nothing to base a number on
    tokens_max: Optional[int] = None
    basis: Literal["history", "preset"]
    runs_considered: int = 0


class VersionInfo(BaseModel):
    current: str


class VersionCheck(VersionInfo):
    latest: Optional[str] = None
    update_available: bool = False
    url: Optional[str] = None
    error: Optional[str] = None


class McpClientInfo(BaseModel):
    id: Literal["claude", "codex", "opencode"]
    label: str
    command: Optional[str] = None           # adds the server, for the user's shell
    config_snippet: Optional[str] = None    # the same as text for the settings file
    config_path_hint: Optional[str] = None


class McpTool(BaseModel):
    name: str
    description: str


class McpInfo(BaseModel):
    available: bool
    reason: Optional[str] = None
    clients: list[McpClientInfo]
    tools: list[McpTool]


class RunQueryOut(BaseModel):
    """One search query issued during the run (the research trail)."""
    id: int
    subtopic_id: Optional[int] = None
    round: int = 1
    query: str
    hits: int = 0
    created_at: Optional[str] = None


# --------------------------------------------------------------------------- #
# Ask-the-Report (grounded follow-up Q&A)
# --------------------------------------------------------------------------- #

class SearchRequest(BaseModel):
    """A search without a research run."""
    query: str = Field(min_length=2, max_length=500)
    limit: int = Field(default=10, ge=1, le=50)
    scope: Optional[ResearchScope] = None
    language: Optional[str] = Field(default=None, max_length=10)


class SearchHit(BaseModel):
    title: str
    url: str
    kind: str
    provider: str
    authors: list[str] = Field(default_factory=list)
    venue: Optional[str] = None
    published_date: Optional[str] = None
    doi: Optional[str] = None
    cited_by_count: Optional[int] = None
    is_oa: bool = False
    snippet: str = ""
    evidence_type: str = "unknown"
    match_score: int = 0
    integrity: SourceIntegrity = Field(default_factory=SourceIntegrity)


class SearchResults(BaseModel):
    total: int  # hits before ``limit``
    ranking: Literal["model", "words"]
    results: list[SearchHit]


class LibraryRun(BaseModel):
    run_id: int
    project_id: int
    question: str
    status: str
    started_at: str
    finished_at: Optional[str] = None
    has_report: bool = False


class LibraryHit(BaseModel):
    """A passage of a stored source (``source_id``) or of a report (without one)."""
    run_id: int
    question: str
    text: str
    source_id: Optional[int] = None
    title: Optional[str] = None
    url: Optional[str] = None
    integrity: SourceIntegrity = Field(default_factory=SourceIntegrity)


class RunProgress(BaseModel):
    run_id: int
    question: str
    status: str
    step: Optional[str] = None  # the part of the pipeline that worked last
    round: int = 0
    sources_found: int = 0
    sources_kept: int = 0
    report_languages: list[str] = Field(default_factory=list)  # finished reports
    pause_reason: Optional[str] = None
    pause_message: Optional[str] = None
    resume_at: Optional[str] = None
    error: Optional[str] = None


class AskRequest(BaseModel):
    """A follow-up question answered ONLY from a run's gathered sources."""
    question: str = Field(min_length=2)
    language: Optional[str] = None  # answer language; auto-detected from the question if omitted


class AskAnswerOut(BaseModel):
    id: int
    question: str
    answer: str
    # Source ids cited in the answer, in [n] order (index+1 == the inline [n]).
    references: list[int] = Field(default_factory=list)
    # False when no relevant source text was found (the answer says so instead of
    # guessing) — the UI can flag the answer as ungrounded.
    grounded: bool = True
    created_at: Optional[str] = None


# --------------------------------------------------------------------------- #
# GitHub repo discovery
# --------------------------------------------------------------------------- #

class RepoSearchCreate(BaseModel):
    """Create a repo search (F2 smart search) or trending run (F1)."""
    mode: Literal["search", "trending"] = "search"
    query: Optional[str] = None                    # NL query for F2; ignored for trending
    ui_language: Literal["tr", "en"] = "tr"        # card output language
    filters: dict[str, Any] = Field(default_factory=dict)
    depth: Optional[RepoDepth] = None              # repo preset


class RepoCardOut(BaseModel):
    id: int
    full_name: str
    url: str
    description: Optional[str] = None
    stars: int = 0
    forks: int = 0
    open_issues: int = 0
    language: Optional[str] = None
    topics: list[str] = Field(default_factory=list)
    license: Optional[str] = None
    pushed_at: Optional[str] = None
    created_at_gh: Optional[str] = None
    momentum: Optional[float] = None
    readme_excerpt: Optional[str] = None
    ai_summary: Optional[str] = None
    ai_problem: Optional[str] = None
    ai_how: Optional[str] = None
    ai_when: Optional[str] = None
    ai_maturity: Optional[str] = None
    why_relevant: Optional[str] = None
    # Per-signal score breakdown (relevance/popularity/momentum/activity/health + final).
    score: dict[str, Any] = Field(default_factory=dict)
    ord: int = 0


class RepoSearchOut(BaseModel):
    id: int
    mode: str = "search"
    query: Optional[str] = None
    intent: Optional[str] = None
    filters: dict[str, Any] = Field(default_factory=dict)
    ui_language: str = "tr"
    status: str = "created"
    error: Optional[str] = None
    run_id: Optional[int] = None
    # Cross-repo comparison (persisted so a reopened search still shows it).
    comparison: Optional[dict[str, Any]] = None
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    llm_calls: int = 0
    created_at: Optional[str] = None


class RepoSearchDetail(RepoSearchOut):
    """A repo search plus its result cards (the GET-detail response)."""
    cards: list[RepoCardOut] = Field(default_factory=list)


class RepoCollectionItemOut(BaseModel):
    id: int
    full_name: str
    url: Optional[str] = None
    note: Optional[str] = None
    added_at: Optional[str] = None


class RepoCollectionOut(BaseModel):
    id: int
    name: str
    created_at: Optional[str] = None
    item_count: int = 0
    items: list[RepoCollectionItemOut] = Field(default_factory=list)


class RepoCollectionCreate(BaseModel):
    name: str = Field(min_length=1)


class RepoCollectionItemCreate(BaseModel):
    full_name: str = Field(min_length=1)
    url: Optional[str] = None
    note: Optional[str] = None


class RepoAskRequest(BaseModel):
    """A follow-up question answered ONLY from a saved repo's README."""
    question: str = Field(min_length=2)
    full_name: Optional[str] = None  # which card's README (defaults to the top card)
    language: Optional[str] = None


# RepoAskOut is structurally identical to AskAnswerOut — reuse that response DTO.


# --------------------------------------------------------------------------- #
# Human-in-the-loop approval
# --------------------------------------------------------------------------- #

class SubtopicEdit(BaseModel):
    """A node in the user-edited approval tree (id<0 means newly added)."""
    id: int
    parent_id: Optional[int] = None
    question: str
    perspective: Optional[str] = None
    keep: bool = True


class ApprovalDecision(BaseModel):
    approved_subtopics: list[SubtopicEdit]
    extra_instructions: Optional[str] = None


class ResumeRequest(BaseModel):
    """``active_llm``: absent = continue as before, null = back to the saved
    selection, a value = use that backend for the rest of this run."""
    active_llm: Optional["ActiveLLM"] = None


# --------------------------------------------------------------------------- #
# Settings / hardware / LLM status
# --------------------------------------------------------------------------- #

class ModelMap(BaseModel):
    """Per-agent model assignment. Values are litellm model identifiers.

    One optional field per role in ``config.AGENT_ROLES`` (kept in sync). The
    repo_* roles drive the GitHub repo-discovery graph.
    """
    planner: Optional[str] = None
    moderator: Optional[str] = None
    synthesizer: Optional[str] = None
    verifier: Optional[str] = None
    repo_planner: Optional[str] = None
    repo_explainer: Optional[str] = None


class LocalModelOption(BaseModel):
    model: str
    label: str
    min_ram_gb: int
    fits: bool  # does the user's RAM comfortably fit this tier?


class HardwareInfo(BaseModel):
    total_ram_gb: float
    available_ram_gb: float
    cpu_count: int
    recommended_local_model: str
    options: list[LocalModelOption] = Field(default_factory=list)


class ProviderStatus(BaseModel):
    name: str
    kind: Literal["cloud", "local", "web", "academic"]
    available: bool
    requires_key: bool = False
    note: Optional[str] = None
    # Credential status for cloud providers (non-secret): whether a key is
    # stored, where it came from, and a last-4 hint when knowable.
    key_set: bool = False
    key_source: Optional[str] = None  # "vault" | "env"
    key_hint: Optional[str] = None


class LLMStatus(BaseModel):
    """What the default model resolves to right now.

    ``mode`` is "none" when it cannot be used; ``note`` then says why:
    vault_locked | no_key | endpoint_not_configured | ollama_unavailable.
    (``note`` can also be vault_locked while ``auto`` runs on a lesser backend
    because the stored cloud keys are locked.)

    A pinned CLI always has mode "cli". ``note`` then holds a problem known without
    asking the CLI: cli_not_installed | cli_unreachable | cli_signed_out |
    cli_limit_reached | cli_error. GET /settings/cli-providers has the details.
    """
    mode: Literal["cloud", "local", "none", "custom", "cli"]
    active_provider: Optional[str] = None
    note: Optional[str] = None
    default_model: Optional[str] = None  # used by every role without an override
    effective_models: ModelMap
    cloud_providers: list[str] = Field(default_factory=list)
    ollama_available: bool = False
    ollama_models: list[str] = Field(default_factory=list)


class CliModelInfo(BaseModel):
    id: str  # the CLI's own model name, without a "cli/..." prefix
    label: str
    efforts: list[str] = Field(default_factory=list)
    default_effort: Optional[str] = None
    is_default: bool = False


class CliLimit(BaseModel):
    """One usage window of a subscription. five_hour and seven_day are the usual ids."""
    id: str
    label: str
    used_percent: float
    resets_at: Optional[str] = None


class CliProviderStatus(BaseModel):
    """An agent CLI installed on this computer and what its account can do now."""
    id: Literal["claude", "codex", "opencode"]
    label: str
    state: Literal[
        "checking", "not_installed", "signed_out", "ready", "limit_reached", "error",
        "unreachable",  # the app runs in a container, the CLI (if any) on the host
    ]
    version: Optional[str] = None
    path: Optional[str] = None
    path_source: Optional[Literal["custom", "known", "path"]] = None
    custom_path: Optional[str] = None
    config_dir: Optional[str] = None
    account: Optional[str] = None
    plan: Optional[str] = None
    models: list[CliModelInfo] = Field(default_factory=list)
    limits: list[CliLimit] = Field(default_factory=list)
    searched_paths: list[str] = Field(default_factory=list)
    login_command: str
    install_command: str
    error: Optional[str] = None
    checked_at: Optional[str] = None
    # preset -> role -> full model id, ready to be saved as the model map
    presets: dict[str, dict[str, str]] = Field(default_factory=dict)


class CliProviderUpdate(BaseModel):
    """Absent fields stay as they are; null goes back to automatic detection."""
    path: Optional[str] = Field(default=None, max_length=4096)
    config_dir: Optional[str] = Field(default=None, max_length=4096)


class CliTestBody(BaseModel):
    model: Optional[str] = None
    effort: Optional[str] = None


class VaultStatus(BaseModel):
    """Non-secret status of the encrypted API-key vault."""
    configured: bool = False  # a master password has been set
    unlocked: bool = False    # the derived key is loaded in memory this process
    providers: list[str] = Field(default_factory=list)  # cloud names with a stored key


class ActiveLLM(BaseModel):
    """Which LLM backend the user pinned (``auto`` = cloud-if-key-else-local)."""
    kind: Literal["auto", "cloud", "ollama", "custom", "cli"] = "auto"
    provider: Optional[str] = None  # cloud provider, or claude|codex|opencode for "cli"
    model: Optional[str] = None     # None = the backend's default model
    effort: Optional[str] = None    # reasoning effort ("cli" only)

    @model_validator(mode="after")
    def _check_provider(self) -> "ActiveLLM":
        if self.kind == "cloud" and self.provider not in CLOUD_DEFAULTS:
            raise ValueError(f"provider must be one of {', '.join(CLOUD_DEFAULTS)}")
        if self.kind == "cli" and self.provider not in CLI_PROVIDERS:
            raise ValueError(f"provider must be one of {', '.join(CLI_PROVIDERS)}")
        if self.kind == "cli" and self.model and ("#" in self.model or is_cli(self.model)):
            raise ValueError("model must be the CLI's own model name")
        return self


class CustomEndpoint(BaseModel):
    """A self-hosted OpenAI-compatible endpoint (LM Studio / vLLM / llama.cpp …)."""
    base_url: Optional[str] = None
    model: Optional[str] = None
    key_set: bool = False  # whether an (encrypted) endpoint key is stored


class SettingsOut(BaseModel):
    # The user's saved overrides ONLY (null = inherit). What each role really
    # uses is in ``llm.effective_models``.
    model_map: ModelMap
    weights: ScoreWeights
    require_approval: bool
    use_local_llm: bool = True
    keep_threshold: float
    max_subtopics: int
    results_per_source: int
    depth: str = "quick"
    max_research_rounds: int = 3
    gap_min_sources: int = 3
    query_variants: int = 3
    snowball_top_k: int = 8
    depth_presets: dict[str, Any] = Field(default_factory=dict)
    hardware: HardwareInfo
    llm: LLMStatus
    providers: list[ProviderStatus] = Field(default_factory=list)
    # LLM provider/endpoint configuration (UI-editable; keys via the vault).
    vault: VaultStatus = Field(default_factory=VaultStatus)
    active_llm: ActiveLLM = Field(default_factory=ActiveLLM)
    custom_endpoint: CustomEndpoint = Field(default_factory=CustomEndpoint)
    ollama_base_url: str = "http://localhost:11434"
    local_model: Optional[str] = None
    # provider -> default litellm model id, so the per-role picker can offer a
    # correctly-prefixed cloud option without duplicating CLOUD_DEFAULTS.
    cloud_defaults: dict[str, str] = Field(default_factory=dict)
    # Whether a GitHub token (vault or env) is available for repo discovery — the
    # UI nudges the user to add one when False (keyless rate limits are tight).
    github_key_set: bool = False


class SettingsUpdate(BaseModel):
    """PATCH body. Absent = unchanged; present and null = reset to the default.

    The same goes for each role inside ``model_map``.
    """
    model_map: Optional[ModelMap] = None
    weights: Optional[ScoreWeights] = None
    require_approval: Optional[bool] = None
    use_local_llm: Optional[bool] = None
    keep_threshold: Optional[float] = Field(default=None, ge=0, le=1)
    max_subtopics: Optional[int] = Field(default=None, ge=1)
    results_per_source: Optional[int] = Field(default=None, ge=1)
    depth: Optional[SearchDepth] = None
    max_research_rounds: Optional[int] = Field(default=None, ge=1)
    gap_min_sources: Optional[int] = Field(default=None, ge=1)
    query_variants: Optional[int] = Field(default=None, ge=1)
    snowball_top_k: Optional[int] = Field(default=None, ge=0)
    # LLM provider/endpoint config (non-secret; API keys go via /vault routes).
    active_llm: Optional[ActiveLLM] = None
    ollama_base_url: Optional[str] = None
    local_model: Optional[str] = None
    custom_base_url: Optional[str] = None
    custom_model: Optional[str] = None

    @field_validator("model_map")
    @classmethod
    def _check_cli_ids(cls, value: Optional[ModelMap]) -> Optional[ModelMap]:
        for role in AGENT_ROLES:
            model = getattr(value, role, None)
            if is_cli(model) and parse_cli(model) is None:
                raise ValueError(f"{role}: invalid CLI model id {model!r}")
        return value


# --------------------------------------------------------------------------- #
# Streaming events (SSE)
# --------------------------------------------------------------------------- #

EventType = Literal[
    "run_started", "status", "node_started", "node_finished",
    "plan", "subtopic", "awaiting_approval",
    "source_found", "source_scored", "query", "claim", "citation_verified",
    "token", "report", "report_grounding", "report_quality", "run_cost",
    "run_finished", "error", "log",
    # run_paused {reason, message, provider, resume_at}
    # llm_warning {kind, message, provider}: a model call failed, the run goes on
    # report_reset {language}: discard the report text streamed so far
    "run_paused", "llm_warning", "report_reset",
    # second_opinion_started {model, total}, claim_review {claim_id, model, verdict,
    # rationale}, second_opinion_finished {model, checked, agreed, disagreed, error}
    "second_opinion_started", "claim_review", "second_opinion_finished",
    # GitHub repo-discovery frames (the repo graph; run_id slot carries search_id):
    "repo_found", "repo_scored", "repo_card", "repo_comparison",
    "rate_limit", "repo_finished",
]


class ResearchEvent(BaseModel):
    """A single SSE frame streamed to the UI agent-trace view."""
    type: EventType
    run_id: int
    seq: int = 0
    node: Optional[str] = None
    message: Optional[str] = None
    data: dict[str, Any] = Field(default_factory=dict)


SubtopicOut.model_rebuild()
ClaimOut.model_rebuild()
ProjectCreate.model_rebuild()
ResumeRequest.model_rebuild()
