"""Translate user filters into GitHub Search API qualifier strings.

Pure, defensive helpers shared by the planner (F2 query variants) and the
deterministic trending curation (F1). Every value is coerced/validated so a
malformed filter can never produce an invalid query — it's just dropped.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _clean_token(value: Any) -> str:
    """A single search token safe to splice into a qualifier (no spaces/quotes)."""
    return re.sub(r"[^\w.\-/+]", "", str(value or "")).strip()


def build_qualifiers(filters: dict | None) -> str:
    """Build the trailing qualifier string (e.g. ``language:Python stars:>100 fork:false``).

    Recognized filter keys: ``language``, ``min_stars`` (int), ``license``
    (spdx/key), ``pushed_after`` / ``created_after`` (YYYY-MM-DD), ``topics``
    (list[str]), ``hide_forks`` (bool, default True), ``hide_archived`` (bool).
    """
    f = filters or {}
    parts: list[str] = []

    lang = _clean_token(f.get("language"))
    if lang:
        parts.append(f"language:{lang}")

    try:
        min_stars = int(f.get("min_stars"))
        if min_stars > 0:
            parts.append(f"stars:>={min_stars}")
    except (TypeError, ValueError):
        pass

    lic = _clean_token(f.get("license"))
    if lic:
        parts.append(f"license:{lic.lower()}")

    for key, qual in (("pushed_after", "pushed"), ("created_after", "created")):
        val = str(f.get(key) or "").strip()
        if _DATE_RE.match(val):
            parts.append(f"{qual}:>={val}")

    topics = f.get("topics")
    if isinstance(topics, list):
        for t in topics[:5]:
            tok = _clean_token(t)
            if tok:
                parts.append(f"topic:{tok.lower()}")

    # hide forks by default (discovery drops them too, but excluding at the API
    # keeps the candidate budget for real projects).
    if f.get("hide_forks", True):
        parts.append("fork:false")
    if f.get("hide_archived", True):
        parts.append("archived:false")

    return " ".join(parts)


def _days_ago_iso(days: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))
    return dt.strftime("%Y-%m-%d")


def trending_queries(
    filters: dict | None, *, created_within_days: int = 90, min_stars: int = 50
) -> list[str]:
    """Deterministic trending query set: recent + gaining, sorted by stars.

    Produces one broad query plus per-topic/language refinements so the search
    surfaces new-but-popular repos across the requested niche.
    """
    f = dict(filters or {})
    # Merge the trending window/floor into the filters (user filters win if set).
    f.setdefault("created_after", _days_ago_iso(created_within_days))
    try:
        user_min = int(f.get("min_stars") or 0)
    except (TypeError, ValueError):
        user_min = 0
    f["min_stars"] = max(user_min, int(min_stars))

    base = build_qualifiers(f).strip()
    queries: list[str] = []
    if base:
        queries.append(base)

    # If topics were given, also issue a per-topic query for better coverage.
    topics = f.get("topics")
    if isinstance(topics, list) and len(topics) > 1:
        for t in topics[:3]:
            tok = _clean_token(t)
            if not tok:
                continue
            sub = dict(f)
            sub["topics"] = [tok]
            q = build_qualifiers(sub).strip()
            if q and q not in queries:
                queries.append(q)

    # Fallback so trending is never an empty search.
    if not queries:
        queries.append(f"stars:>={f['min_stars']} created:>={f['created_after']}")
    return queries
