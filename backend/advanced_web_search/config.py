"""
Central configuration for Advanced Web Search.

Everything is optional. With no environment variables and no API keys,
Advanced Web Search runs against keyless web/academic sources and a local Ollama model
(if Ollama is installed). Adding a cloud API key automatically upgrades the
default models — see `llm/provider.py` for routing.

Settings precedence (low -> high):
    built-in defaults  ->  .env / environment  ->  persisted app_settings (DB)

The DB-persisted overrides are applied at runtime by the settings service;
this module only owns process/env-level configuration and sane defaults.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from . import paths

# Before Settings and before any provider-key lookup reads os.environ.
paths.load_env_files()

# Agent roles that can each be assigned their own model.
#   planner/moderator/synthesizer/verifier -> the research graph.
#   repo_planner/repo_explainer            -> the GitHub repo-discovery graph
#     (repo_planner: NL intent -> search plan; repo_explainer: per-repo card +
#      the optional comparison). Ranking there is non-LLM, so there is NO
#      repo_ranker. Adding a role here ripples into ModelMap (schemas.py ->
#      types.ts) + the Settings model-map UI — keep those in sync.
AgentRole = Literal[
    "planner", "moderator", "synthesizer", "verifier",
    "repo_planner", "repo_explainer",
]
AGENT_ROLES: tuple[AgentRole, ...] = (
    "planner", "moderator", "synthesizer", "verifier",
    "repo_planner", "repo_explainer",
)

# ---------------------------------------------------------------------------
# Local model tiers, keyed by approximate available system RAM (GB).
# Used by llm/hardware.py to recommend a default local model the user's
# machine can actually run. The user can always override in Settings.
# Model ids are Ollama tags (provider prefix added by the LLM layer).
# ---------------------------------------------------------------------------
LOCAL_MODEL_TIERS: list[dict] = [
    {"min_ram_gb": 0, "model": "qwen3:1.7b", "label": "Tiny (<8 GB RAM)"},
    {"min_ram_gb": 8, "model": "qwen3:4b", "label": "Small (8-16 GB RAM)"},
    {"min_ram_gb": 16, "model": "qwen3:8b", "label": "Balanced (16-32 GB RAM)"},
    {"min_ram_gb": 32, "model": "qwen3:14b", "label": "Large (32-64 GB RAM)"},
    {"min_ram_gb": 64, "model": "qwen3:30b", "label": "X-Large (64 GB+ RAM)"},
]

# Cloud "cheap + great" defaults, chosen per provider when a key is present.
# Strings are litellm model identifiers. Providers retire models: check the
# `deprecation_date` in litellm's model map before changing one.
CLOUD_DEFAULTS: dict[str, str] = {
    "anthropic": "anthropic/claude-haiku-5-5",
    "openai": "openai/gpt-6-luna",
    "gemini": "gemini/gemini-3.8-flash",
    "groq": "groq/openai/gpt-oss-120b",
    "deepseek": "deepseek/deepseek-flash",
    "openrouter": "openrouter/anthropic/claude-haiku-5.5",
}

# Stronger sibling per provider, used by llm.provider.escalate() to re-verify a
# CONTESTED claim with a more capable model when a cloud key is present ("Small
# LMs Need Strong Verifiers", 2404.17140). A provider whose default is already
# its strongest cheap option maps to itself (escalation is then a no-op).
CLOUD_STRONG: dict[str, str] = {
    "anthropic": "anthropic/claude-sonnet-5-6",
    "openai": "openai/gpt-6.2-sol",
    "gemini": "gemini/gemini-pro-latest",
    "groq": "groq/openai/gpt-oss-120b",
    "deepseek": "deepseek/deepseek-v4-pro",
    "openrouter": "openrouter/anthropic/claude-sonnet-5.5",
}

# Default multi-signal source-ranking weights (must sum to ~1.0).
DEFAULT_SCORE_WEIGHTS: dict[str, float] = {
    "relevance": 0.40,
    "authority": 0.15,
    "recency": 0.15,
    "citation_impact": 0.15,
    "evidence": 0.15,
}

# ---------------------------------------------------------------------------
# Search-depth presets. A single user choice ("how comprehensive?") drives the
# breadth knobs AND the deeper-search behaviours:
#   max_research_rounds  -> iterative gap-driven follow-up search rounds
#   snowball / snowball_top_k -> citation snowballing (refs + citing works)
#   bilingual            -> TR<->EN query expansion per sub-question
#   recursion_depth      -> how many levels the gap loop may add sub-questions
# ---------------------------------------------------------------------------
# NOTE on report_max_tokens: this caps the synthesizer's streamed report length.
# 8000 stays within the output limit of common 8K-output models, so a long
# report is not rejected with a 400. Reasoning models also spend this budget on
# thinking; llm.provider adds headroom for that on top. The old hard-coded 4000
# truncated long reports mid-section.
# Quality and cost knobs that ride along on the preset (the project's "one user
# choice drives everything" convention):
#   evidence_chars -> how much source text the report prompt may carry. Models with
#                   a small context get less, see graph/nodes/common.text_limit().
#   self_refine  -> critique the draft against the evidence, then revise it once.
#                   Off for the fast presets (two extra LLM calls per language).
#   crag         -> Corrective-RAG sufficiency gate in the gap node: grade each
#                   sub-question by the ranker's ABSOLUTE rerank confidence
#                   (Correct/Ambiguous/Incorrect) instead of a raw kept-source
#                   COUNT, trigger a targeted follow-up only on the weak ones,
#                   and early-exit the gap loop when every sub-question is already
#                   well-covered (don't burn the round budget). Falls back to the
#                   count proxy when the reranker is degraded. Off for quick.
#   outline_revision -> let the gap node revise the OUTLINE from what was actually
#                   retrieved: a one-shot (round 1) pass that proposes new angles
#                   the sources reveal but the planner missed (additive, deduped,
#                   capped). Biased additive to avoid oscillation. Deep+ only.
#   max_citations -> how many claim/source pairs the verifier checks. They are
#                   judged in batches, so this drives the number of verifier calls.
#   second_look  -> judge the claims that no source backed once more, in ONE batch
#                   and with more of the source text.
#   verifier_escalation -> use a stronger model for that second look when there is
#                   one (next Ollama tier, RAM-clamped, or the provider's strong
#                   cloud sibling). Deep+ only.
#   max_llm_calls -> backstop for the whole run, about twice what a clean pass
#                   needs. When it is reached, optional calls are skipped and the
#                   user is told; the report itself is always written.
DEPTH_PRESETS: dict[str, dict] = {
    "quick": {
        "max_subtopics": 4, "results_per_source": 6, "max_sources_per_subtopic": 12,
        "max_research_rounds": 1, "snowball": False, "snowball_top_k": 0,
        "bilingual": False, "recursion_depth": 1, "report_max_tokens": 4000,
        "evidence_chars": 24_000, "self_refine": False, "query_variants": 1,
        "crag": False, "outline_revision": False, "max_citations": 20,
        "second_look": False, "verifier_escalation": False, "max_llm_calls": 14,
    },
    "standard": {
        "max_subtopics": 8, "results_per_source": 8, "max_sources_per_subtopic": 20,
        "max_research_rounds": 2, "snowball": False, "snowball_top_k": 0,
        "bilingual": True, "recursion_depth": 1, "report_max_tokens": 6000,
        "evidence_chars": 40_000, "self_refine": False, "query_variants": 3,
        "crag": True, "outline_revision": False, "max_citations": 30,
        "second_look": True, "verifier_escalation": False, "max_llm_calls": 24,
    },
    "deep": {
        "max_subtopics": 12, "results_per_source": 10, "max_sources_per_subtopic": 30,
        "max_research_rounds": 3, "snowball": True, "snowball_top_k": 8,
        "bilingual": True, "recursion_depth": 2, "report_max_tokens": 8000,
        "evidence_chars": 70_000, "self_refine": True, "query_variants": 3,
        "crag": True, "outline_revision": True, "max_citations": 40,
        "second_look": True, "verifier_escalation": True, "max_llm_calls": 36,
    },
    "exhaustive": {
        "max_subtopics": 18, "results_per_source": 12, "max_sources_per_subtopic": 45,
        "max_research_rounds": 4, "snowball": True, "snowball_top_k": 15,
        "bilingual": True, "recursion_depth": 2, "report_max_tokens": 8000,
        "evidence_chars": 100_000, "self_refine": True, "query_variants": 3,
        "crag": True, "outline_revision": True, "max_citations": 60,
        "second_look": True, "verifier_escalation": True, "max_llm_calls": 46,
    },
}
# Ollama loads a model with a 4k context unless told otherwise and then silently
# drops the start of a longer prompt, i.e. the evidence. The limits below are
# characters of quoted text per prompt and leave room for the answer.
LOCAL_CONTEXT_TOKENS = 12_288
LOCAL_TEXT_CHARS = 12_000
# A self-hosted endpoint does not tell its context size.
CUSTOM_TEXT_CHARS = 24_000
DEFAULT_DEPTH = "quick"


def depth_preset(name: str | None) -> dict:
    """Return a copy of a depth preset (falls back to the default)."""
    return dict(DEPTH_PRESETS.get(name or DEFAULT_DEPTH, DEPTH_PRESETS[DEFAULT_DEPTH]))


# ---------------------------------------------------------------------------
# GitHub repo-discovery presets. One user choice ("how thorough?") drives the
# breadth knobs for the separate repo graph, mirroring DEPTH_PRESETS:
#   max_candidates -> repos pulled from the Search API (before enrich)
#   top_n          -> cards kept after ranking (the shown result set)
#   enrich_top_k   -> repos whose README + full metadata are fetched (core-REST
#                     spend; the readme/metadata calls are 60/hr keyless so this
#                     is clamped hard in keyless mode by the runner)
#   query_variants -> how many query variants the repo_planner emits (recall)
#   comparison     -> run the cross-repo comparison node when >=2 strong results
# ---------------------------------------------------------------------------
REPO_PRESETS: dict[str, dict] = {
    "quick": {
        "max_candidates": 15, "top_n": 5, "enrich_top_k": 8,
        "query_variants": 2, "comparison": False,
    },
    "standard": {
        "max_candidates": 30, "top_n": 8, "enrich_top_k": 15,
        "query_variants": 3, "comparison": True,
    },
    "deep": {
        "max_candidates": 50, "top_n": 12, "enrich_top_k": 25,
        "query_variants": 5, "comparison": True,
    },
}
DEFAULT_REPO_PRESET = "standard"

# Keyless GitHub caps (Search 10/min, core REST 60/hr): clamp the enrich fan-out
# and candidate breadth low when no token is present so a single search can't
# blow the hourly budget. The runner applies these when has_github is False.
REPO_KEYLESS_CAPS: dict[str, int] = {"max_candidates": 18, "enrich_top_k": 5}


def repo_preset(name: str | None) -> dict:
    """Return a copy of a repo-discovery preset (falls back to the default)."""
    return dict(REPO_PRESETS.get(name or DEFAULT_REPO_PRESET, REPO_PRESETS[DEFAULT_REPO_PRESET]))


# ---------------------------------------------------------------------------
# Report OUTPUT languages.
#
# The synthesizer renders the final report in one or MORE of these languages.
# Each requested language is produced by its OWN parallel LLM request, so a
# multi-language run never has to squeeze every language into a single response
# (which would hit the model's output/context limit).
#
# IMPORTANT: this dict is only the MENU the UI offers. A run ONLY ever generates
# the languages the user explicitly selected — by default a single,
# auto-detected language. We never fan out to "all" languages.
#
# Codes are mapped to an English name used to instruct the LLM ("Write the
# report in Turkish"); an English name is more reliable than a bare code.
# ---------------------------------------------------------------------------
REPORT_LANGUAGE_NAMES: dict[str, str] = {
    "tr": "Turkish",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "de": "German",
    "ar": "Arabic",
    "ru": "Russian",
    "zh": "Chinese (Simplified)",
}
SUPPORTED_REPORT_LANGUAGES: tuple[str, ...] = tuple(REPORT_LANGUAGE_NAMES.keys())
DEFAULT_REPORT_LANGUAGE = "en"  # fallback when auto-detection is inconclusive
MAX_REPORT_LANGUAGES = 5        # bound the synthesizer's parallel fan-out per run


def language_name(code: str | None) -> str:
    """Human-readable English name for a language code (for LLM instructions)."""
    if not code:
        return ""
    return REPORT_LANGUAGE_NAMES.get(code.lower().strip(), code)


def sanitize_report_languages(values) -> list[str]:
    """Clean raw report-language input into an ordered, deduped, capped list.

    Keeps the special ``"auto"`` token plus any supported language code
    (lowercased); drops unknowns; dedups preserving order; caps the count at
    ``MAX_REPORT_LANGUAGES``. Returns ``["auto"]`` when nothing usable remains so
    a run always has at least one language to render. The ``"auto"`` token is
    resolved to a concrete language at synthesis time (it needs the query text).
    """
    if isinstance(values, str):
        values = [values]
    out: list[str] = []
    seen: set[str] = set()
    for v in values or []:
        code = str(v or "").lower().strip()
        if not code or code in seen:
            continue
        if code == "auto" or code in REPORT_LANGUAGE_NAMES:
            out.append(code)
            seen.add(code)
        if len(out) >= MAX_REPORT_LANGUAGES:
            break
    return out or ["auto"]


class Settings(BaseSettings):
    """Process/environment-level settings (12-factor friendly)."""

    model_config = SettingsConfigDict(
        env_prefix="AWSEARCH_",
        # `.env` files are already in os.environ, see paths.load_env_files().
        extra="ignore",
    )

    # --- server ---
    host: str = "127.0.0.1"
    port: int = 8787
    log_level: str = "info"

    # --- storage ---
    data_dir: Path = Field(default_factory=paths.default_data_dir)

    # --- local inference ---
    use_local_llm: bool = True  # when False: never probe/fall back to Ollama (cloud-only)
    ollama_base_url: str = "http://localhost:11434"
    local_model: str | None = None  # explicit override; else auto-picked by RAM

    # --- embeddings / reranking (ONNX via fastembed by default) ---
    # 1024-dim multilingual (TR/EN), fastembed-supported. bge-m3 was dropped by
    # newer fastembed; the embedder also falls back to a supported model if the
    # configured one can't load, so vector search never silently turns off.
    embed_model: str = "intfloat/multilingual-e5-large"
    embed_dim: int = 1024
    # Multilingual cross-encoder (TR/EN). The previous default "Xenova/bge-reranker-base"
    # is not in fastembed's registry, so it silently fell back to this same model — set it
    # explicitly to drop the failed-load attempt (and confusing log) at startup.
    rerank_model: str = "jinaai/jina-reranker-v2-base-multilingual"
    use_torch_models: bool = False  # opt-in to sentence-transformers/torch path

    # --- retrieval ---
    rrf_k: int = 60
    rerank_top_k: int = 50
    keep_threshold: float = 0.45  # final_score below this is dropped

    # --- research run limits ---
    max_subtopics: int = 12
    results_per_source: int = 8
    max_sources_per_subtopic: int = 25
    verifier_max_iterations: int = 1  # rewrites after verification; 0 turns them off, 1 is the most
    require_approval: bool = True  # HITL gate before expensive retrieval

    # Runs working at the same time; more are queued. Per kind (research, repo search).
    max_concurrent_runs: int = Field(default=2, ge=1)

    # --- comprehensiveness / deep-search ---
    depth: str = DEFAULT_DEPTH            # quick | standard | deep | exhaustive
    max_research_rounds: int = 3          # iterative gap-driven follow-up rounds (cap)
    gap_min_sources: int = 3             # a sub-question with fewer kept sources is "under-covered"
    query_variants: int = 3              # bilingual/paraphrase query variants per sub-question
    snowball_top_k: int = 8              # # of top academic sources to snowball from

    # --- github repo discovery ---
    repo_depth: str = DEFAULT_REPO_PRESET      # quick | standard | deep
    repo_max_candidates: int = 30              # repos pulled from Search before enrich
    repo_top_n: int = 8                        # cards kept after ranking
    repo_enrich_top_k: int = 15                # repos whose README + metadata are fetched
    repo_created_within_days: int = 90         # trending "new" window
    repo_min_stars: int = 50                   # trending minimum stars
    trending_snapshot_ttl_h: int = 24          # throttle star-velocity snapshots

    # --- optional provider keys / contact (mirrors .env.example) ---
    contact_email: str | None = None
    searxng_url: str | None = None

    @field_validator("data_dir", mode="before")
    @classmethod
    def _blank_data_dir_is_unset(cls, value):
        # `AWSEARCH_DATA_DIR=` would otherwise mean the current directory.
        return value or paths.default_data_dir()

    # ----- derived paths -----
    @property
    def data_path(self) -> Path:
        p = self.data_dir.expanduser().resolve()
        # Research and encrypted keys: a folder we create is not for other users.
        p.mkdir(mode=0o700, parents=True, exist_ok=True)
        return p

    @property
    def db_path(self) -> Path:
        return self.data_path / paths.DB_FILENAME

    @property
    def model_cache_path(self) -> Path:
        p = self.data_path / "models_cache"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def http_cache_path(self) -> Path:
        p = self.data_path / "http_cache"
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ----- provider key detection (read from raw env, not prefixed) -----
    @property
    def available_cloud_providers(self) -> list[str]:
        """Cloud providers with a key present, in preference order."""
        order = [
            ("anthropic", "ANTHROPIC_API_KEY"),
            ("openai", "OPENAI_API_KEY"),
            ("gemini", "GEMINI_API_KEY"),
            ("groq", "GROQ_API_KEY"),
            ("deepseek", "DEEPSEEK_API_KEY"),
            ("openrouter", "OPENROUTER_API_KEY"),
        ]
        return [name for name, env in order if os.getenv(env)]

    @property
    def has_tavily(self) -> bool:
        return bool(os.getenv("TAVILY_API_KEY"))

    @property
    def has_core(self) -> bool:
        return bool(os.getenv("CORE_API_KEY"))

    @property
    def has_brave(self) -> bool:
        return bool(os.getenv("BRAVE_API_KEY"))

    @property
    def has_openalex_key(self) -> bool:
        return bool(os.getenv("OPENALEX_API_KEY"))

    @property
    def has_semantic_scholar_key(self) -> bool:
        return bool(os.getenv("SEMANTIC_SCHOLAR_API_KEY"))

    @property
    def has_github(self) -> bool:
        # Env-only check (the vault can't be imported here without a cycle). The
        # GitHub client resolves the real precedence vault > env at call time;
        # this property is the cheap "is a token in the environment?" signal.
        return bool(os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN"))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
