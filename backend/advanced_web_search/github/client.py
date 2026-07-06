"""
Async GitHub REST client — reuses the shared HTTP stack (``utils/http.py``).

Token-optional (vault > GITHUB_TOKEN env > none) and rate-limit-aware: search
returns whatever it could gather plus a :class:`RateInfo` read from GitHub's
``X-RateLimit-*`` headers so callers can stop fanning out when the budget is
spent. Import-safe and NEVER raises — every function degrades to ``[]``/``None``
and logs, matching the provider contract.

Rate limits (for reference):
  * Search API:  10 req/min keyless,  30 req/min authed.
  * Core REST (readme/metadata): 60 req/hr keyless, 5000 req/hr authed.
"""

from __future__ import annotations

import base64
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Optional

from ..utils.http import fetch_json_meta, fetch_text, is_safe_url

log = logging.getLogger("advanced_web_search.github.client")

_API = "https://api.github.com"

# Cache windows. Search/metadata staleness for stars is acceptable (spec) and
# these TTLs align with the once/24h trending-snapshot throttle so two snapshots
# never read the same cached star count (which would zero out star-velocity).
_SEARCH_TTL = 3_600      # 1h — trending/search results
_META_TTL = 86_400       # 24h — a repo's metadata at a point in time
_README_TTL = 86_400     # 24h — README rarely changes hour-to-hour
_README_MAX_CHARS = 20_000  # cap README text handed to the LLM


def has_github_token() -> bool:
    """Whether a GitHub token is resolvable right now (vault-unlocked or env)."""
    return bool(_token())


def _token() -> Optional[str]:
    """Resolve the token: vault (if unlocked) > ``GITHUB_TOKEN`` env > none."""
    try:
        from ..llm import vault

        val = vault.effective_github_token()
        if val:
            return val
    except Exception:
        pass
    return os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN") or None


def _headers() -> dict:
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    token = _token()
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


@dataclass
class RateInfo:
    """GitHub rate-limit budget parsed from response headers."""

    remaining: Optional[int] = None
    limit: Optional[int] = None
    reset: Optional[int] = None  # epoch seconds when the window resets
    exhausted: bool = False      # remaining == 0 or a 429/secondary-limit hit
    authed: bool = False         # a token was attached to the request

    def to_public(self) -> dict:
        return {
            "remaining": self.remaining,
            "limit": self.limit,
            "reset": self.reset,
            "exhausted": bool(self.exhausted),
            "authed": bool(self.authed),
        }


@dataclass
class RepoSearchResult:
    """Outcome of a search call: repos + the rate-limit budget + total hits."""

    items: list[dict] = field(default_factory=list)
    rate: RateInfo = field(default_factory=RateInfo)
    total_count: int = 0
    status: int = 0


def _rate_from_headers(headers: dict, status: int) -> RateInfo:
    def _int(key: str) -> Optional[int]:
        try:
            return int(headers.get(key))
        except Exception:
            return None

    remaining = _int("x-ratelimit-remaining")
    limit = _int("x-ratelimit-limit")
    reset = _int("x-ratelimit-reset")
    # GitHub's secondary/abuse limit returns 403 + Retry-After while the PRIMARY
    # budget header can still read > 0, so gate the 403 case on Retry-After (not a
    # bare 403, which also covers a bad token / blocked query).
    secondary = status == 403 and "retry-after" in headers
    exhausted = status == 429 or secondary or (remaining is not None and remaining <= 0)
    if reset is None and secondary:
        reset = _int("retry-after")  # seconds, best-effort
    return RateInfo(
        remaining=remaining,
        limit=limit,
        reset=reset,
        exhausted=bool(exhausted),
        authed=bool(_token()),
    )


async def search_repos(
    query: str,
    *,
    sort: str = "stars",
    order: str = "desc",
    per_page: int = 30,
    page: int = 1,
    cache_ttl: int = _SEARCH_TTL,
) -> RepoSearchResult:
    """Search repositories. Never raises; returns an empty result on any failure.

    ``sort`` is one of ``stars|forks|help-wanted-issues|updated`` (GitHub best-
    match when falsy). The result carries a :class:`RateInfo` so the caller can
    stop fanning out once the budget is spent.
    """
    q = (query or "").strip()
    if not q:
        return RepoSearchResult()
    params: dict[str, Any] = {"q": q, "per_page": max(1, min(int(per_page), 100)), "page": max(1, int(page))}
    if sort:
        params["sort"] = sort
    if order:
        params["order"] = order
    try:
        data, status, headers = await fetch_json_meta(
            f"{_API}/search/repositories",
            params=params,
            headers=_headers(),
            cache_ttl=cache_ttl,
            retries=2,
        )
    except Exception as exc:  # fetch_json_meta already swallows, but be safe
        log.warning("github search failed for %r: %s", q, exc)
        return RepoSearchResult()

    rate = _rate_from_headers(headers, status)
    if not isinstance(data, dict):
        return RepoSearchResult(rate=rate, status=status)
    items = data.get("items") or []
    return RepoSearchResult(
        items=[it for it in items if isinstance(it, dict)][: int(per_page)],
        rate=rate,
        total_count=int(data.get("total_count") or 0),
        status=status,
    )


async def get_repo(owner: str, repo: str) -> Optional[dict]:
    """Full metadata for a single repo (when a search payload is thin). None on failure."""
    owner = (owner or "").strip()
    repo = (repo or "").strip()
    if not owner or not repo:
        return None
    try:
        data, _st, _hdrs = await fetch_json_meta(
            f"{_API}/repos/{owner}/{repo}",
            headers=_headers(),
            cache_ttl=_META_TTL,
            retries=2,
        )
    except Exception as exc:
        log.warning("github get_repo failed for %s/%s: %s", owner, repo, exc)
        return None
    return data if isinstance(data, dict) else None


async def fetch_readme(
    owner: str, repo: str, *, ref: Optional[str] = None, max_chars: int = _README_MAX_CHARS
) -> Optional[str]:
    """Fetch a repo's README as plain text (truncated). None when absent/failed.

    Uses the contents-readme API (handles any README filename + default branch),
    decoding the base64 body; falls back to the response's ``download_url`` (a
    raw.githubusercontent URL) via the SSRF-guarded text fetcher.
    """
    owner = (owner or "").strip()
    repo = (repo or "").strip()
    if not owner or not repo:
        return None
    params = {"ref": ref} if ref else None
    try:
        data, _st, _hdrs = await fetch_json_meta(
            f"{_API}/repos/{owner}/{repo}/readme",
            params=params,
            headers=_headers(),
            cache_ttl=_README_TTL,
            retries=2,
        )
    except Exception as exc:
        log.warning("github fetch_readme failed for %s/%s: %s", owner, repo, exc)
        return None
    if not isinstance(data, dict):
        return None

    content = data.get("content") or ""
    if (data.get("encoding") or "") == "base64" and content:
        try:
            text = base64.b64decode(content).decode("utf-8", "replace").strip()
            if text:
                return text[:max_chars]
        except Exception:
            pass
    dl = data.get("download_url")
    if isinstance(dl, str) and is_safe_url(dl):
        raw = await fetch_text(dl)
        if raw:
            return raw.strip()[:max_chars]
    return None


# --------------------------------------------------------------------------- #
# Payload helpers
# --------------------------------------------------------------------------- #

def is_low_quality_repo(item: dict) -> bool:
    """Drop forks, archived, disabled, and mirror repos (discovery hygiene)."""
    if not isinstance(item, dict):
        return True
    if item.get("fork") or item.get("archived") or item.get("disabled"):
        return True
    if item.get("mirror_url"):
        return True
    return False


def _safe_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def normalize_repo(item: dict) -> dict:
    """Flatten a GitHub repo payload into the fields enrich/rank/explain need.

    Defensive: any missing/oddly-typed field degrades to a neutral default so a
    single malformed payload can't sink the batch.
    """
    item = item if isinstance(item, dict) else {}
    owner = item.get("owner") if isinstance(item.get("owner"), dict) else {}
    lic = item.get("license") if isinstance(item.get("license"), dict) else {}
    topics = item.get("topics")
    if not isinstance(topics, list):
        topics = []
    full_name = str(item.get("full_name") or "").strip()
    if not full_name and owner.get("login") and item.get("name"):
        full_name = f"{owner.get('login')}/{item.get('name')}"
    return {
        "full_name": full_name,
        "url": item.get("html_url") or (f"https://github.com/{full_name}" if full_name else None),
        "description": (str(item.get("description") or "")).strip() or None,
        "stars": _safe_int(item.get("stargazers_count")),
        "forks": _safe_int(item.get("forks_count")),
        "open_issues": _safe_int(item.get("open_issues_count")),
        "language": item.get("language") or None,
        "topics": [str(t) for t in topics if t][:20],
        "license": lic.get("spdx_id") or lic.get("key") or None,
        "pushed_at": item.get("pushed_at") or None,
        "created_at_gh": item.get("created_at") or None,
        "default_branch": item.get("default_branch") or None,
        "owner": owner.get("login") or None,
        "homepage": item.get("homepage") or None,
    }
