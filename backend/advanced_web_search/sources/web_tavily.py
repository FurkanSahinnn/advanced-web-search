"""Tavily web search provider (requires TAVILY_API_KEY)."""

from __future__ import annotations

import os
from email.utils import parsedate_to_datetime
from typing import Optional

from ..config import get_settings
from ..utils.http import get_client
from ..utils.text import clean_text
from .base import SourceCandidate, SourceProvider, iso_date
from .scope import Scope


def _date(value: Optional[str]) -> Optional[str]:
    """Tavily dates news results as an ISO or an RFC 2822 string."""
    if iso_date(value):
        return iso_date(value)
    try:
        return parsedate_to_datetime(value).date().isoformat() if value else None
    except (TypeError, ValueError):
        return None


class TavilyProvider(SourceProvider):
    name = "tavily"
    kind = "web"
    requires_key = True
    filters_domains = True

    def enabled(self) -> bool:
        return get_settings().has_tavily

    async def search(
        self,
        query: str,
        *,
        limit: int = 8,
        scope: Optional[Scope] = None,
        language: Optional[str] = None,
    ) -> list[SourceCandidate]:
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key:
            return []

        payload = {
            "api_key": api_key,
            "query": query,
            "max_results": limit,
            "search_depth": "advanced",
        }
        if scope:
            limits = {"include_domains": list(scope.include), "exclude_domains": list(scope.exclude),
                      "start_date": scope.since, "end_date": scope.until}
            payload |= {k: v for k, v in limits.items() if v}
        try:
            client = await get_client()
            resp = await client.post("https://api.tavily.com/search", json=payload)
            resp.raise_for_status()
            data = resp.json()
        except Exception:
            return []
        if not data:
            return []

        out: list[SourceCandidate] = []
        for r in (data.get("results") or [])[:limit]:
            try:
                url = r.get("url") or ""
                if not url:
                    continue
                cand = SourceCandidate(
                    title=clean_text(r.get("title")) or url,
                    url=url,
                    provider=self.name,
                    kind="web",
                    abstract=clean_text(r.get("content")) or None,
                    published_date=_date(r.get("published_date")),
                    raw=dict(r),
                )
                out.append(cand.normalize())
            except Exception:
                continue
        return out
