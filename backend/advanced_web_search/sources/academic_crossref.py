"""Crossref academic provider (keyless; polite pool when contact_email set)."""

from __future__ import annotations

from typing import Optional

from ..config import get_settings
from ..utils.http import fetch_json
from ..utils.text import clean_text
from . import integrity
from .base import SourceCandidate, SourceProvider, plain_text
from .scope import Scope


class CrossrefProvider(SourceProvider):
    name = "crossref"
    kind = "academic"
    requires_key = False

    def enabled(self) -> bool:
        return True

    async def search(
        self,
        query: str,
        *,
        limit: int = 8,
        scope: Optional[Scope] = None,
        language: Optional[str] = None,
    ) -> list[SourceCandidate]:
        params = {
            "query": query,
            "rows": limit,
            "select": "DOI,title,subtitle,author,container-title,issued,abstract,type,link,"
                      "is-referenced-by-count,URL",
        }
        email = get_settings().contact_email
        if email:
            params["mailto"] = email
        if scope and scope.dated:
            ends = (("from-pub-date", scope.since), ("until-pub-date", scope.until))
            params["filter"] = ",".join(f"{name}:{day}" for name, day in ends if day)

        try:
            data = await fetch_json("https://api.crossref.org/works", params=params)
        except Exception:
            return []
        if not data:
            return []

        items = (data.get("message") or {}).get("items") or []
        out: list[SourceCandidate] = []
        for it in items[:limit]:
            try:
                cand = self._map(it)
                if cand is not None:
                    out.append(cand)
            except Exception:
                continue
        return out

    def _map(self, it: dict) -> Optional[SourceCandidate]:
        doi = it.get("DOI")
        titles = it.get("title") or []
        title = plain_text(titles[0]) if titles else None
        subtitles = it.get("subtitle") or []
        subtitle = plain_text(subtitles[0]) if subtitles else None
        if title and subtitle and subtitle.lower() not in title.lower():
            title = f"{title}: {subtitle}"

        authors: list[str] = []
        for a in it.get("author") or []:
            name = " ".join(
                p for p in (a.get("given"), a.get("family")) if p
            ).strip() or clean_text(a.get("name"))  # organisations have only a name
            if name:
                authors.append(name)

        containers = it.get("container-title") or []
        venue = plain_text(containers[0]) if containers else None

        published_date = self._date_from_issued(it.get("issued"))

        url = it.get("URL") or (f"https://doi.org/{doi}" if doi else "")
        title = title or url
        if not url:
            return None
        pdf_url = next(
            (link.get("URL") for link in it.get("link") or []
             if link.get("content-type") == "application/pdf" and link.get("URL")), None,
        )

        cand = SourceCandidate(
            title=title,
            url=url,
            provider=self.name,
            kind="preprint" if it.get("type") == "posted-content" else "academic",
            authors=authors,
            venue=venue,
            published_date=published_date,
            abstract=plain_text(it.get("abstract")),
            pdf_url=pdf_url,
            doi=doi,
            cited_by_count=it.get("is-referenced-by-count"),
            integrity=integrity.from_crossref(it),
            raw=dict(it),
        )
        return cand.normalize()

    @staticmethod
    def _date_from_issued(issued: Optional[dict]) -> Optional[str]:
        if not issued:
            return None
        parts = (issued.get("date-parts") or [[]])[0]
        if not parts:
            return None
        y = parts[0]
        if y is None:
            return None
        if len(parts) >= 3 and parts[1] and parts[2]:
            return f"{int(y):04d}-{int(parts[1]):02d}-{int(parts[2]):02d}"
        if len(parts) >= 2 and parts[1]:
            return f"{int(y):04d}-{int(parts[1]):02d}"
        return f"{int(y):04d}"
