"""
Repo-specific ranking (non-LLM), mirroring ``scoring/ranker.py`` but with
signals that fit GitHub repositories instead of academic/web sources.

Five normalized ``[0,1]`` signals, weight-normalized, combined into a final
score. Weights are mode-dependent (search vs trending, which weights momentum
up) and user-editable via ``app_settings`` (namespaced ``repo_score_weights`` /
``repo_trending_weights``). Relevance is the dominant signal — the cross-encoder
rerank of the repo's name+description+README against the intent — with a
keyword-overlap fallback when the reranker degrades to identity mode.

Never raises: any failure yields a neutral breakdown so one bad repo can't sink
the batch.
"""

from __future__ import annotations

import logging
import math
import re
from datetime import datetime, timezone
from typing import Optional

from ..embeddings import reranker

log = logging.getLogger("advanced_web_search.scoring.repo_ranker")

_RERANK_DOC_CHARS = 2000  # README/description slice fed to the cross-encoder

DEFAULT_REPO_WEIGHTS: dict[str, float] = {
    "relevance": 0.45,
    "popularity": 0.20,
    "momentum": 0.10,
    "activity": 0.15,
    "health": 0.10,
}
# Trending weights momentum + popularity up, relevance down (there's no NL intent).
TRENDING_REPO_WEIGHTS: dict[str, float] = {
    "relevance": 0.20,
    "popularity": 0.20,
    "momentum": 0.40,
    "activity": 0.10,
    "health": 0.10,
}
_SIGNALS = ("relevance", "popularity", "momentum", "activity", "health")


def default_weights(mode: str) -> dict[str, float]:
    return dict(TRENDING_REPO_WEIGHTS if mode == "trending" else DEFAULT_REPO_WEIGHTS)


def _normalize_weights(weights: dict | None, mode: str) -> dict[str, float]:
    base = default_weights(mode)
    w: dict[str, float] = {}
    for k in _SIGNALS:
        try:
            w[k] = max(0.0, float((weights or {}).get(k, base[k])))
        except Exception:
            w[k] = base[k]
    total = sum(w.values())
    if total <= 0:
        return base
    return {k: v / total for k, v in w.items()}


def _min_max_normalize(values: list[float]) -> list[float]:
    if not values:
        return []
    lo, hi = min(values), max(values)
    if hi - lo < 1e-9:
        return [0.6 for _ in values]  # all-equal -> neutral
    return [(v - lo) / (hi - lo) for v in values]


def _log_scale(value: float, ceiling: float) -> float:
    """log10-scaled 0..1 (value at/above ``ceiling`` -> 1.0)."""
    try:
        v = max(0.0, float(value))
    except Exception:
        return 0.0
    if v <= 0:
        return 0.0
    return min(1.0, math.log10(v + 1) / math.log10(ceiling + 1))


def _days_since(iso: Optional[str]) -> Optional[float]:
    if not iso:
        return None
    try:
        s = str(iso).replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
    except Exception:
        return None


def _activity(repo: dict) -> float:
    """Freshness of the last push: <=7d -> 1.0, decaying to ~0 past a year."""
    days = _days_since(repo.get("pushed_at"))
    if days is None:
        return 0.3
    if days <= 7:
        return 1.0
    if days >= 365:
        return 0.05
    # linear decay between 7 and 365 days
    return max(0.05, 1.0 - (days - 7) / (365 - 7))


def _health(repo: dict) -> float:
    """Maturity/health: README + license + description present, sane issue ratio."""
    score = 0.0
    if (repo.get("readme_excerpt") or "").strip():
        score += 0.4
    if repo.get("license"):
        score += 0.2
    if (repo.get("description") or "").strip():
        score += 0.2
    stars = float(repo.get("stars") or 0)
    issues = float(repo.get("open_issues") or 0)
    # A low open-issue-to-star ratio reads as maintained; guard div-by-zero.
    if stars > 0:
        ratio = issues / stars
        score += 0.2 if ratio < 0.2 else (0.1 if ratio < 0.6 else 0.0)
    return max(0.0, min(1.0, score))


_WORD_RE = re.compile(r"[a-z0-9]+")


def _keyword_overlap(query: str, repo: dict) -> float:
    """Fallback relevance when the reranker is degraded: token overlap 0..1."""
    q_tokens = set(_WORD_RE.findall((query or "").lower()))
    if not q_tokens:
        return 0.5
    hay = " ".join(str(x) for x in [
        repo.get("full_name"), repo.get("description"),
        " ".join(repo.get("topics") or []), repo.get("language"),
    ] if x).lower()
    doc_tokens = set(_WORD_RE.findall(hay))
    if not doc_tokens:
        return 0.0
    return len(q_tokens & doc_tokens) / len(q_tokens)


def _doc_for(repo: dict) -> str:
    parts = [
        repo.get("full_name") or "",
        repo.get("description") or "",
        " ".join(repo.get("topics") or []),
        (repo.get("readme_excerpt") or "")[:_RERANK_DOC_CHARS],
    ]
    return "\n".join(p for p in parts if p).strip()


async def score_repos(
    query: str,
    repos: list[dict],
    *,
    weights: dict | None = None,
    mode: str = "search",
) -> list[dict]:
    """Score each repo; return a NEW list of repos with ``score`` + ``final_score``.

    Each returned dict is the input repo shallow-copied with:
      ``score``: the per-signal breakdown + final,
      ``final_score``: float in [0,1],
      ``kept``: whether final >= a soft threshold (advisory; callers take top-N).
    Order is preserved; the caller sorts + caps. Never raises.
    """
    if not repos:
        return []
    norm_w = _normalize_weights(weights, mode)

    # --- relevance via cross-encoder rerank (dominant signal) ---
    docs = [_doc_for(r) for r in repos]
    raw_scores: list[float] = []
    try:
        raw_scores = await reranker.arerank(query or "", docs)
    except Exception as exc:
        log.warning("repo rerank failed: %s", exc)
        raw_scores = []

    degraded = False
    try:
        degraded = reranker.current_mode() != "cross_encoder"
    except Exception:
        degraded = True

    if len(raw_scores) == len(repos) and not degraded:
        relevances = _min_max_normalize([float(x) for x in raw_scores])
    else:
        # Degraded / mismatched: fall back to keyword overlap (still intent-aware).
        degraded = True
        relevances = [_keyword_overlap(query, r) for r in repos]

    out: list[dict] = []
    for repo, relevance in zip(repos, relevances):
        try:
            comps = {
                "relevance": float(relevance),
                "popularity": _log_scale(repo.get("stars") or 0, 100_000),
                "momentum": _log_scale(repo.get("momentum") or 0, 100),
                "activity": _activity(repo),
                "health": _health(repo),
            }
            final_score = max(0.0, min(1.0, sum(norm_w[k] * comps[k] for k in comps)))
            breakdown = {
                **{k: round(comps[k], 4) for k in comps},
                "final": round(final_score, 6),
                "match_score": int(round(final_score * 100)),
                "weights": {k: round(v, 4) for k, v in norm_w.items()},
                "reranker_degraded": bool(degraded),
            }
        except Exception as exc:
            log.warning("scoring repo %s failed: %s", repo.get("full_name"), exc)
            final_score = 0.0
            breakdown = dict.fromkeys(_SIGNALS, 0.0)
            breakdown.update({"final": 0.0, "match_score": 0, "weights": norm_w,
                              "reranker_degraded": bool(degraded)})
        out.append({**repo, "score": breakdown, "final_score": final_score, "kept": final_score >= 0.35})
    return out
