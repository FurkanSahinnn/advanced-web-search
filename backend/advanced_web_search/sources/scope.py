"""
The limits a user put on the sources of a run (``runs.config.scope``).

Providers narrow their search where their API can (dates, ``site:``), so that the few
hits they return are not wasted. That is only a hint: ``problem`` decides about every
hit, whoever found it.

Domains match on label boundaries: "example.com" covers www.example.com, not
notexample.com. For web pages the address decides. A scholarly work has no single
address: the index that found it usually links to doi.org. So every address the index
knows for the work counts (publisher page, PDF, repository copies):

* included, if one of them is on an included domain. A work of which only resolver and
  index addresses are known is left out, because nobody can say that it matches;
* excluded, if its own link or all of its other known addresses are on excluded domains.

Dates may be incomplete ("2023"): a hit is out only if no day it could mean lies inside
the period. Undated hits stay, as most web pages have no date; the ranker moves them down.
"""

from __future__ import annotations

import dataclasses
import re
from collections.abc import Iterable, Mapping
from typing import Any, Optional
from urllib.parse import urlsplit

# Addresses that say nothing about who published a work.
_RESOLVERS = (
    "doi.org", "openalex.org", "api.crossref.org", "crossref.org", "semanticscholar.org",
    "doaj.org", "core.ac.uk", "europepmc.org", "pubmed.ncbi.nlm.nih.gov",
)
# Search engines cut long queries, and each part is a search of its own.
_SITES_PER_QUERY = 6
_MAX_QUERIES = 3
_MAX_EXCLUDED_HINTS = 6


@dataclasses.dataclass(frozen=True)
class Scope:
    kinds: tuple[str, ...] = ("web", "academic")
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    since: str = ""  # YYYY-MM-DD
    until: str = ""

    @classmethod
    def of(cls, config: Optional[Mapping[str, Any]]) -> "Scope":
        """From ``runs.config.scope`` as stored (models.schemas.ResearchScope)."""
        config = config or {}
        kinds = tuple(k for k in ("web", "academic") if k in (config.get("kinds") or ()))
        return cls(
            kinds or cls.kinds,
            tuple(config.get("include_domains") or ()), tuple(config.get("exclude_domains") or ()),
            str(config.get("since") or "")[:10], str(config.get("until") or "")[:10],
        )

    @property
    def dated(self) -> bool:
        return bool(self.since or self.until)

    def __bool__(self) -> bool:
        return self != Scope()

    def period(self, sep: str = "-", first: str = "1000-01-01", last: str = "3000-12-31") -> tuple[str, str]:
        """(from, to) for an API that needs both ends."""
        return (self.since or first).replace("-", sep), (self.until or last).replace("-", sep)

    def web_queries(self, query: str) -> list[str]:
        """``query`` with ``site:`` operators, in parts if there are many domains."""
        minus = "".join(f" -site:{d}" for d in self.exclude[:_MAX_EXCLUDED_HINTS])
        if not self.include:
            return [query + minus]
        size = max(_SITES_PER_QUERY, -(-len(self.include) // _MAX_QUERIES))
        parts = [self.include[i:i + size] for i in range(0, len(self.include), size)]
        return [
            f"{query} " + (f"site:{p[0]}" if len(p) == 1 else
                           "(" + " OR ".join(f"site:{d}" for d in p) + ")") + minus
            for p in parts
        ]

    def problem(self, cand: Any) -> Optional[str]:
        """Why a SourceCandidate is out of scope: "kind", "domain", "date"; None if it is in."""
        web = cand.kind == "web"
        if ("web" if web else "academic") not in self.kinds:
            return "kind"
        if (self.include or self.exclude) and not self._domains_ok(cand, web):
            return "domain"
        # Comparing as many characters as the date has gives incomplete dates the benefit.
        day = re.match(r"\d{4}(-\d{2}(-\d{2})?)?", str(cand.published_date or ""))
        if day and self.since and day[0] < self.since[:len(day[0])]:
            return "date"
        if day and self.until and day[0] > self.until[:len(day[0])]:
            return "date"
        return None

    def _domains_ok(self, cand: Any, web: bool) -> bool:
        own = _host(cand.url)
        if matches(own, self.exclude):
            return False
        if web:
            return not self.include or matches(own, self.include)
        hosts = {own, _host(cand.pdf_url), *_hosts_in(cand.raw)} - {""}
        publishers = [h for h in hosts if not matches(h, _RESOLVERS)]
        if publishers and all(matches(h, self.exclude) for h in publishers):
            return False
        # Someone may well ask for europepmc.org, so resolvers count when they are named.
        return not self.include or any(matches(h, self.include) for h in hosts)

    def clean(self, cand: Any) -> None:
        """Do not fetch the copy that lies on an excluded domain."""
        if cand.pdf_url and matches(_host(cand.pdf_url), self.exclude):
            cand.pdf_url = None


def matches(host: str, domains: Iterable[str]) -> bool:
    return any(host == d or host.endswith("." + d) for d in domains)


def _host(url: Any) -> str:
    try:
        host = (urlsplit(str(url or "").strip()).hostname or "").rstrip(".").removeprefix("www.")
        return host.encode("idna").decode("ascii").lower()  # as the scope stores them
    except ValueError:  # includes UnicodeError
        return ""


def _hosts_in(raw: Any, depth: int = 0) -> set[str]:
    """Hosts of the addresses in an API's record of a work."""
    if depth > 5:
        return set()
    found: set[str] = set()
    if isinstance(raw, dict):
        for key, value in raw.items():
            name = str(key).lower()
            if isinstance(value, str):
                # e.g. landing_page_url, pdf_url, URL, downloadUrl
                if name.endswith("url") and "license" not in name:
                    found.add(_host(value))
            elif name not in ("license", "reference", "references", "author", "authors", "authorships"):
                found |= _hosts_in(value, depth + 1)
    elif isinstance(raw, list):
        for item in raw[:50]:
            found |= _hosts_in(item, depth + 1)
    return found - {""}
