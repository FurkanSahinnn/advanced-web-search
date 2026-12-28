"""OpenAlex academic provider (keyless; uses OPENALEX_API_KEY if present)."""

from __future__ import annotations

import os
from typing import Optional

from ..config import get_settings
from ..utils.http import fetch_json
from ..utils.text import clean_text
from . import integrity
from .base import SourceCandidate, SourceProvider, bare_doi, iso_date, plain_text
from .scope import Scope


class OpenAlexProvider(SourceProvider):
    name = "openalex"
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
        params = {"search": query, "per_page": limit}
        email = get_settings().contact_email
        if email:
            params["mailto"] = email
        api_key = os.getenv("OPENALEX_API_KEY")
        if api_key:
            params["api_key"] = api_key
        if dates := date_filter(scope):
            params["filter"] = dates

        try:
            data = await fetch_json("https://api.openalex.org/works", params=params)
        except Exception:
            return []
        if data is None:
            return []

        out: list[SourceCandidate] = []
        for r in (data.get("results") or [])[:limit]:
            try:
                cand = self._map(r)
                if cand is not None:
                    out.append(cand)
            except Exception:
                continue
        return out

    def _map(self, r: dict) -> Optional[SourceCandidate]:
        return map_work(r, provider=self.name)


def date_filter(scope: Optional[Scope]) -> str:
    """The period of a scope as an OpenAlex filter, "" if there is none."""
    ends = (("from_publication_date", scope and scope.since), ("to_publication_date", scope and scope.until))
    return ",".join(f"{name}:{day}" for name, day in ends if day)


def _abstract(inverted: Optional[dict]) -> Optional[str]:
    """OpenAlex sends abstracts as {word: [positions]} only; put the words back."""
    if not isinstance(inverted, dict):
        return None
    at = {p: w for w, ps in inverted.items() for p in ps or [] if isinstance(p, int)}
    return plain_text(" ".join(at[p] for p in sorted(at)))


def map_work(r: dict, *, provider: str) -> Optional[SourceCandidate]:
    """Map an OpenAlex work object (search results and citation snowballing)."""
    doi = bare_doi(r.get("doi"))
    authors = [
        clean_text((a.get("author") or {}).get("display_name"))
        for a in (r.get("authorships") or [])
        if (a.get("author") or {}).get("display_name")
    ]
    primary = r.get("primary_location") or {}
    best_oa = r.get("best_oa_location") or {}
    open_access = r.get("open_access") or {}
    pdf_url = primary.get("pdf_url") or best_oa.get("pdf_url")

    # The work id links to an OpenAlex record page, not to the publication.
    url = (
        (f"https://doi.org/{doi}" if doi else None)
        or primary.get("landing_page_url")
        or best_oa.get("landing_page_url")
        or pdf_url
        or r.get("id")
        or ""
    )
    if not url:
        return None
    venue = (primary.get("source") or {}).get("display_name")
    return SourceCandidate(
        title=plain_text(r.get("display_name") or r.get("title")) or url,
        url=url,
        provider=provider,
        kind="preprint" if r.get("type") == "preprint" else "academic",
        authors=authors,
        venue=clean_text(venue) or None,
        published_date=r.get("publication_date") or iso_date(r.get("publication_year")),
        abstract=_abstract(r.get("abstract_inverted_index")),
        pdf_url=pdf_url,
        doi=doi,
        cited_by_count=r.get("cited_by_count"),
        is_oa=bool(open_access.get("is_oa")),
        integrity=integrity.from_openalex(r),
        # The index repeats the abstract word by word; it is by far the largest field.
        raw={k: v for k, v in r.items() if k != "abstract_inverted_index"},
    ).normalize()
