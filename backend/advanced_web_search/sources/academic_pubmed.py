"""PubMed academic provider (keyless NCBI E-utilities).

Lookup: esearch -> id list, esummary -> per-article metadata, efetch -> abstracts.
Polite ``tool``/``email`` params are added when a contact email is configured.
Defensive throughout: any failure returns [].
"""

from __future__ import annotations

import re
from typing import Optional
from urllib.parse import urlencode
from xml.etree import ElementTree

from ..config import get_settings
from ..utils.http import fetch_json, fetch_text
from ..utils.text import clean_text
from . import integrity
from .base import SourceCandidate, SourceProvider, iso_date, plain_text
from .scope import Scope

_ESEARCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
_ESUMMARY = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi"
_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"


def parse_abstracts(xml: str) -> dict[str, str]:
    """{pmid: abstract} from a PubmedArticleSet document."""
    out: dict[str, str] = {}
    if not xml.strip():
        return out
    for article in ElementTree.fromstring(xml).iter("MedlineCitation"):
        parts = []
        for node in article.iterfind("./Article/Abstract/AbstractText"):
            text = clean_text("".join(node.itertext()))
            label = (node.get("Label") or "").capitalize()
            if text:
                parts.append(f"{label}: {text}" if label else text)
        pmid = article.findtext("./PMID")
        if pmid and parts:
            out[pmid.strip()] = "\n".join(parts)
    return out


class PubMedProvider(SourceProvider):
    name = "pubmed"
    kind = "academic"
    requires_key = False

    def enabled(self) -> bool:
        return True

    def _politeness(self) -> dict:
        params: dict = {"tool": "advanced-web-search"}
        email = get_settings().contact_email
        if email:
            params["email"] = email
        return params

    async def search(
        self,
        query: str,
        *,
        limit: int = 8,
        scope: Optional[Scope] = None,
        language: Optional[str] = None,
    ) -> list[SourceCandidate]:
        q = (query or "").strip()
        if not q:
            return []

        search_params = {
            "db": "pubmed",
            "term": q,
            "retmax": limit,
            "retmode": "json",
            **self._politeness(),
        }
        if scope and scope.dated:
            first, last = scope.period("/")
            search_params |= {"datetype": "pdat", "mindate": first, "maxdate": last}
        try:
            sdata = await fetch_json(_ESEARCH, params=search_params)
        except Exception:
            return []
        if not sdata:
            return []

        try:
            ids = ((sdata.get("esearchresult") or {}).get("idlist")) or []
        except Exception:
            ids = []
        ids = [str(i) for i in ids if str(i).strip()][:limit]
        if not ids:
            return []

        summary_params = {
            "db": "pubmed",
            "id": ",".join(ids),
            "retmode": "json",
            **self._politeness(),
        }
        try:
            data = await fetch_json(_ESUMMARY, params=summary_params)
        except Exception:
            return []
        if not data:
            return []

        result = data.get("result") or {}
        abstracts, notices = await self._details(ids)
        out: list[SourceCandidate] = []
        for uid in ids:
            r = result.get(uid)
            if not isinstance(r, dict):
                continue
            try:
                cand = self._map(uid, r, abstracts.get(uid), notices.get(uid))
                if cand is not None:
                    out.append(cand)
            except Exception:
                continue
        return out

    async def _details(self, ids: list[str]) -> tuple[dict[str, str], dict[str, dict]]:
        """({pmid: abstract}, {pmid: integrity}), which the summary endpoint does not have."""
        params = {"db": "pubmed", "id": ",".join(ids), "retmode": "xml", **self._politeness()}
        try:
            xml = await fetch_text(f"{_EFETCH}?{urlencode(params)}")
            return parse_abstracts(xml or ""), integrity.from_pubmed_xml(xml or "")
        except Exception:
            return {}, {}

    def _map(self, uid: str, r: dict, abstract: Optional[str] = None,
             notices: Optional[dict] = None) -> Optional[SourceCandidate]:
        title = plain_text(r.get("title"))

        authors = [
            clean_text(a.get("name"))
            for a in (r.get("authors") or [])
            if isinstance(a, dict) and a.get("name")
        ]
        authors = [a for a in authors if a]

        venue = clean_text(r.get("source") or r.get("fulljournalname")) or None

        published = (
            iso_date(r.get("sortpubdate")) or iso_date(r.get("pubdate")) or iso_date(r.get("epubdate"))
        )
        ids = {
            (aid.get("idtype") or "").lower(): (aid.get("value") or "").strip()
            for aid in r.get("articleids") or [] if isinstance(aid, dict)
        }
        raw = dict(r)
        pmcid = re.search(r"PMC\d+", ids.get("pmc") or ids.get("pmcid") or "")
        if pmcid:
            raw["pmcid"] = pmcid.group(0)  # lets sources.fulltext find the open-access text

        url = f"https://pubmed.ncbi.nlm.nih.gov/{uid}/"
        title = title or url

        cand = SourceCandidate(
            title=title,
            url=url,
            provider=self.name,
            kind="academic",
            authors=authors,
            venue=venue,
            published_date=published,
            abstract=abstract,
            doi=ids.get("doi") or None,
            is_oa=bool(pmcid),
            integrity=integrity.merge(integrity.from_publication_types(r.get("pubtype")), notices),
            raw=raw,
        )
        return cand.normalize()
