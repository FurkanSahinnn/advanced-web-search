"""Thin async GitHub client for the repo-discovery flow.

Not a ``SourceProvider`` (kept out of the research fan-out); a standalone client
over the shared HTTP stack (``utils/http.py``) that is import-safe and never
raises — every call degrades to an empty/None result and logs.
"""

from .client import (
    RateInfo,
    RepoSearchResult,
    fetch_readme,
    get_repo,
    has_github_token,
    is_low_quality_repo,
    normalize_repo,
    search_repos,
)

__all__ = [
    "RateInfo",
    "RepoSearchResult",
    "fetch_readme",
    "get_repo",
    "has_github_token",
    "is_low_quality_repo",
    "normalize_repo",
    "search_repos",
]
