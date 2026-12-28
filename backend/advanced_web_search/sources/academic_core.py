"""CORE academic provider (requires CORE_API_KEY).

CORE aggregates open-access research papers and frequently exposes a direct
full-text download URL, which we surface as ``pdf_url`` for downstream OA
enrichment. Defensive throughout: any failure returns [].
"""

from __future__ import annotations

import os
from datetime import date
from typing import Optional

from ..utils.http import fetch_json
from ..utils.text import clean_text, truncate
from .base import SourceCandidate, SourceProvider, extract_arxiv_id, iso_date, plain_text

_SEARCH_URL = "https://api.core.ac.uk/v3/search/works"
_FULLTEXT_CHARS = 8000


class CoreProvider(SourceProvider):
    name = "core"
    kind = "academic"
    requires_key = True

    def enabled(self) -> bool:
        return bool(os.getenv("CORE_API_KEY"))

    async def search(
        self,
        query: str,
        *,
        limit: int = 8,
        since: Optional[date] = None,
        language: Optional[str] = None,
    ) -> list[SourceCandidate]:
        api_key = os.getenv("CORE_API_KEY")
        if not api_key:
            return []
        q = (query or "").strip()
        if not q:
            return []

        params = {"q": q, "limit": limit}
        headers = {"Authorization": f"Bearer {api_key}"}
        try:
            data = await fetch_json(_SEARCH_URL, params=params, headers=headers)
        except Exception:
            return []
        if not data:
            return []

        results = data.get("results") or []
        out: list[SourceCandidate] = []
        for r in results[:limit]:
            try:
                cand = self._map(r)
                if cand is not None:
                    out.append(cand)
            except Exception:
                continue
        return out

    def _map(self, r: dict) -> Optional[SourceCandidate]:
        title = clean_text(r.get("title"))

        authors = [
            clean_text(a.get("name"))
            for a in (r.get("authors") or [])
            if isinstance(a, dict) and a.get("name")
        ]
        authors = [a for a in authors if a]

        year = r.get("yearPublished")
        published_date = iso_date(r.get("publishedDate")) or (str(year) if year else None)

        doi = r.get("doi") or None
        if doi:
            doi = (
                str(doi)
                .replace("https://doi.org/", "")
                .replace("http://doi.org/", "")
                .strip()
                or None
            )

        pdf_url = r.get("downloadUrl")
        if not pdf_url:
            for u in r.get("sourceFulltextUrls") or []:
                if u:
                    pdf_url = u
                    break

        journals = [j.get("title") for j in r.get("journals") or [] if isinstance(j, dict)]
        venue = clean_text(next((j for j in journals if j), None) or r.get("publisher")) or None
        arxiv_id = extract_arxiv_id(str(r.get("arxivId") or ""))
        display = next(
            (link.get("url") for link in r.get("links") or []
             if isinstance(link, dict) and link.get("type") == "display"), None,
        )
        full_text = clean_text(r.get("fullText"))

        url = (
            (f"https://doi.org/{doi}" if doi else None)
            or display
            or pdf_url
            or ""
        )
        title = title or url
        if not url:
            return None

        cand = SourceCandidate(
            title=title,
            url=url,
            provider=self.name,
            kind="academic",
            authors=authors,
            venue=venue,
            published_date=published_date,
            abstract=plain_text(r.get("abstract")),
            full_text=truncate(full_text, _FULLTEXT_CHARS) if len(full_text) > 200 else None,
            pdf_url=pdf_url,
            doi=doi,
            arxiv_id=arxiv_id,
            cited_by_count=r.get("citationCount"),
            is_oa=True,
            raw={k: v for k, v in r.items() if k != "fullText"},
        )
        return cand.normalize()
