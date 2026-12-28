"""
Was a publication retracted, corrected, or put in doubt by its publisher?

An "integrity" record is ``{"status", "notice_url", "checked"}`` with status
"retracted", "concern", "corrected" or None. ``checked`` says that a register of such
notices was asked about this very work. None or an unchecked record is NOT a clean bill
of health and must not be shown as one.

Two ways lead to a record: the connectors read what their API says about a hit, and
``look_up`` asks Crossref (whose data includes the Retraction Watch database) about the
DOIs of the sources that were kept, whoever found them. DOIs Crossref does not know are
looked up in OpenAlex.

How the Crossref fields are read. Its documentation describes them inconsistently:

* ``update-to`` belongs to the NOTICE and lists the works it updates. A work with an
  ``update-to`` entry for another DOI is a notice about that work and is itself fine.
* ``updated-by`` belongs to the UPDATED work and lists the notices about it.
* An entry that names the work's own DOI, in either field, is about the work itself:
  some publishers replace the article by its notice under the same DOI.

As ``updated-by`` may be missing, the notices are also searched for directly
(``filter=updates:<doi>``) and matched by the DOI in their ``update-to``.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Iterable
from typing import Any, Optional
from xml.etree import ElementTree

from ..config import get_settings
from ..utils.aio import gather_limited
from ..utils.http import fetch_json
from .base import bare_doi, extract_doi

STATUSES = ("corrected", "concern", "retracted")  # from harmless to serious

_WORKS = "https://api.crossref.org/works"
_OPENALEX = "https://api.openalex.org/works"
_BATCH = 20
_CONCURRENCY = 3
_TIMEOUT = 25.0
_CACHE_TTL = 86_400.0
_MAX_NOTICES = 100

_cache: dict[str, tuple[float, dict]] = {}


def record(status: Optional[str] = None, notice_url: Optional[str] = None,
           checked: bool = False) -> dict:
    return {"status": status, "notice_url": notice_url, "checked": checked}


def merge(a: Optional[dict], b: Optional[dict]) -> Optional[dict]:
    """Both records in one: the more serious status wins."""
    if not a or not b:
        return a or b
    worse, other = (a, b) if _rank(a) >= _rank(b) else (b, a)
    notice = worse.get("notice_url")
    if not notice and worse.get("status") == other.get("status"):
        notice = other.get("notice_url")
    return record(worse.get("status"), notice, bool(a.get("checked") or b.get("checked")))


def public(rec: Optional[dict]) -> dict:
    """The record as the API shows it (``SourceOut.integrity``)."""
    rec = rec or {}
    return record(status_of(rec), rec.get("notice_url") or None, bool(rec.get("checked")))


def _rank(rec: Optional[dict]) -> int:
    status = (rec or {}).get("status")
    return STATUSES.index(status) if status in STATUSES else -1


def status_of(rec: Optional[dict]) -> Optional[str]:
    status = (rec or {}).get("status")
    return status if status in STATUSES else None


def _kind(text: Any) -> Optional[str]:
    """The status a notice of this type puts the work in.

    Crossref says "retraction", "partial_retraction", "withdrawal", "removal",
    "expression_of_concern", "erratum", "correction" ...; the medical databases say
    "RetractionIn", "Retraction in", "ErratumIn", "Expression of concern in" ...
    """
    text = re.sub(r"[\s_-]+", "", str(text or "")).lower()
    if "concern" in text:
        return "concern"
    if "partialretraction" in text:
        return "concern"  # part of the work still stands
    if "retract" in text or text.startswith(("withdraw", "removal")):
        return "retracted"
    if "errat" in text or "corrig" in text or "correct" in text:
        return "corrected"
    return None  # new versions, addenda, clarifications: nothing is wrong with the work


# --------------------------------------------------------------------------- #
# What the connectors read from their own payloads
# --------------------------------------------------------------------------- #

# Publishers put the status in front of the title of the article. A notice is titled
# "Retraction: ..." or "Retraction Note to: ..." instead.
_TITLE = re.compile(r"\s*[\[(]?(?:retracted|withdrawn)(?:\s+(?:article|paper|chapter))?\s*[:\])]", re.I)


def from_title(title: Optional[str]) -> Optional[dict]:
    return record("retracted") if _TITLE.match(title or "") else None


def from_openalex(work: dict) -> Optional[dict]:
    flag = work.get("is_retracted")
    return record("retracted" if flag else None, None, True) if isinstance(flag, bool) else None


def from_publication_types(types: Any) -> Optional[dict]:
    """PubMed's and Europe PMC's lists; "Retraction of Publication" marks a notice."""
    for value in types if isinstance(types, list) else [types]:
        if str(value or "").strip().lower() == "retracted publication":
            return record("retracted")
    return None


def from_europepmc(result: dict) -> Optional[dict]:
    types = (result.get("pubTypeList") or {}).get("pubType")
    found = from_publication_types(types)
    for item in (result.get("commentCorrectionList") or {}).get("commentCorrection") or []:
        kind = str(item.get("type") or "")
        if not re.search(r"\bin$", kind, re.I):
            continue  # "Retraction of": this record is the notice
        if status := _kind(kind):
            where = f"{item.get('source') or 'MED'}/{item['id']}" if item.get("id") else None
            url = f"https://europepmc.org/abstract/{where}" if where else None
            found = merge(found, record(status, url))
    return found


def from_pubmed_xml(xml: str) -> dict[str, dict]:
    """{pmid: record} for the articles in a PubmedArticleSet that have notices."""
    out: dict[str, dict] = {}
    if not xml.strip():
        return out
    for article in ElementTree.fromstring(xml).iter("MedlineCitation"):
        types = [t.text for t in article.iterfind("./Article/PublicationTypeList/PublicationType")]
        found = from_publication_types(types)
        for item in article.iterfind("./CommentsCorrectionsList/CommentsCorrections"):
            kind = item.get("RefType") or ""
            if kind.endswith("In") and (status := _kind(kind)):
                notice = (item.findtext("PMID") or "").strip()
                url = f"https://pubmed.ncbi.nlm.nih.gov/{notice}/" if notice else None
                found = merge(found, record(status, url))
        pmid = (article.findtext("./PMID") or "").strip()
        if pmid and found:
            out[pmid] = found
    return out


# --------------------------------------------------------------------------- #
# Crossref
# --------------------------------------------------------------------------- #

def _doi_of(value: Any) -> str:
    return (bare_doi(str(value or "")) or "").lower()


def _notice(entry: Any, notice_doi: str) -> Optional[dict]:
    """The record an ``update-to``/``updated-by`` entry stands for."""
    if not isinstance(entry, dict):
        return None
    status = _kind(entry.get("type") or entry.get("label"))
    if not status:
        return None
    return record(status, f"https://doi.org/{notice_doi}" if notice_doi else None)


def from_crossref(work: dict) -> Optional[dict]:
    """What a Crossref work record says about this work (see the module docstring)."""
    own = _doi_of(work.get("DOI"))
    titles = work.get("title")
    found = from_title(titles[0] if isinstance(titles, list) and titles else None)
    for entry in work.get("updated-by") or []:
        found = merge(found, _notice(entry, _doi_of(entry.get("DOI")) if isinstance(entry, dict) else ""))
    for entry in work.get("update-to") or []:
        if isinstance(entry, dict) and own and _doi_of(entry.get("DOI")) == own:
            found = merge(found, _notice(entry, own))
    return found


def from_notices(works: Iterable[dict]) -> dict[str, dict]:
    """{doi of the updated work: record} from the records of notices."""
    out: dict[str, dict] = {}
    for work in works:
        notice = _doi_of(work.get("DOI"))
        for entry in work.get("update-to") or []:
            target = _doi_of(entry.get("DOI")) if isinstance(entry, dict) else ""
            if target and (found := _notice(entry, notice)):
                out[target] = merge(out.get(target), found) or found
    return out


async def _crossref_works(name: str, dois: list[str]) -> Optional[list[dict]]:
    params: dict[str, Any] = {
        "filter": ",".join(f"{name}:{d}" for d in dois),
        "rows": _MAX_NOTICES if name == "updates" else len(dois),
    }
    if email := get_settings().contact_email:
        params["mailto"] = email
    # Not cached on disk: the batches differ every time. The results are, in _cache.
    data = await fetch_json(_WORKS, params=params, cache_ttl=0, retries=2)
    items = ((data or {}).get("message") or {}).get("items") if isinstance(data, dict) else None
    return [i for i in items if isinstance(i, dict)] if isinstance(items, list) else None


async def _ask_crossref(dois: list[str]) -> dict[str, dict]:
    works, notices = await asyncio.gather(
        _crossref_works("doi", dois), _crossref_works("updates", dois))
    about = from_notices(notices or [])
    out: dict[str, dict] = {}
    for work in works or []:
        doi = _doi_of(work.get("DOI"))
        if doi in dois:
            # Without the second answer a missing "updated-by" would prove nothing.
            out[doi] = merge(from_crossref(work), record(checked=notices is not None)) or record()
    for doi, found in about.items():
        if doi in dois:
            out[doi] = merge(out.get(doi), {**found, "checked": True}) or found
    return out


async def _ask_openalex(dois: list[str]) -> dict[str, dict]:
    data = await fetch_json(_OPENALEX, params={
        "filter": f"doi:{'|'.join(dois)}", "per_page": len(dois), "select": "doi,is_retracted",
    }, cache_ttl=0, retries=1)
    out: dict[str, dict] = {}
    for work in (data.get("results") or []) if isinstance(data, dict) else []:
        doi = _doi_of(work.get("doi")) if isinstance(work, dict) else ""
        if doi and (found := from_openalex(work)):
            out[doi] = found
    return out


async def look_up(dois: Iterable[str]) -> dict[str, dict]:
    """{doi: record} for every DOI, ``checked`` where a register answered. Never raises."""
    wanted = list(dict.fromkeys(d.lower() for d in dois if d))
    now = time.monotonic()
    out = {d: _cache[d][1] for d in wanted if d in _cache and now - _cache[d][0] < _CACHE_TTL}
    # A comma or pipe would end the value inside a filter (hardly any DOI has one), and
    # something that is no DOI at all could make a register refuse the whole batch.
    todo = [d for d in wanted if d not in out and re.fullmatch(r"10\.\d[\d.]*/[^,|\s]+", d)]
    for ask in (_ask_crossref, _ask_openalex):
        batches = [todo[i:i + _BATCH] for i in range(0, len(todo), _BATCH)]

        async def _bounded(batch: list[str], ask=ask) -> dict[str, dict]:
            async with asyncio.timeout(_TIMEOUT):
                return await ask(batch)

        results = await gather_limited(
            _CONCURRENCY, *(_bounded(b) for b in batches), return_exceptions=True)
        for res in results:
            for doi, rec in res.items() if isinstance(res, dict) else ():
                out[doi] = merge(out.get(doi), rec) or rec
        todo = [d for d in todo if not (out.get(d) or {}).get("checked")]
        if not todo:
            break
    for doi, rec in out.items():
        if rec.get("checked"):
            _cache[doi] = (now, rec)
    return {d: out.get(d) or record() for d in wanted}


def doi_of_source(source: dict) -> Optional[str]:
    """The DOI of a stored source or candidate, lower-cased, if it has one."""
    canonical = str(source.get("canonical_id") or "")
    if canonical.startswith("doi:"):
        return canonical[4:].lower()
    if source.get("doi"):
        return _doi_of(source["doi"]) or None
    return extract_doi(source.get("url")) if "doi.org/" in str(source.get("url") or "") else None
