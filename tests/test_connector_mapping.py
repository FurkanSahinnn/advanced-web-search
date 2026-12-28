"""Every connector on a canned API answer: no field the API sends may get lost."""

from __future__ import annotations

import importlib

import httpx
import pytest

from advanced_web_search.config import get_settings
from advanced_web_search.sources import base, snowball
from advanced_web_search.sources.academic_pubmed import parse_abstracts


def module(name):
    return importlib.import_module(f"advanced_web_search.sources.{name}")


@pytest.fixture
def answer(monkeypatch, fresh_env):
    """Serve canned payloads to one connector and return its results."""
    async def _search(name, *payloads, text=None):
        mod = module(name)
        queue = list(payloads)

        async def _json(url, **kw):
            return queue.pop(0)

        async def _text(url, **kw):
            return text

        for fn, fake in (("fetch_json", _json), ("fetch_text", _text)):
            if hasattr(mod, fn):
                monkeypatch.setattr(mod, fn, fake)
        cls = next(
            c for c in vars(mod).values()
            if isinstance(c, type) and issubclass(c, base.SourceProvider)
            and c is not base.SourceProvider
        )
        return await cls().search("q", limit=5)
    return _search


WORK = {
    "id": "https://openalex.org/W1", "doi": "https://doi.org/10.1234/ABC", "type": "article",
    "display_name": "Solar <i>cells</i>", "publication_date": "2023-04-05", "publication_year": 2023,
    "cited_by_count": 7, "open_access": {"is_oa": True},
    "authorships": [{"author": {"display_name": "Ada L."}}],
    "primary_location": {"landing_page_url": "https://pub.example/1", "source": {"display_name": "Nature"}},
    "best_oa_location": {"pdf_url": "https://pub.example/1.pdf"},
    "abstract_inverted_index": {"Cells": [0], "age": [1, 4], "and": [2], "panels": [3]},
}


async def test_openalex(answer):
    (c,) = await answer("academic_openalex", {"results": [WORK]})
    assert c.abstract == "Cells age and panels age"
    assert (c.title, c.url, c.pdf_url) == (
        "Solar cells", "https://doi.org/10.1234/ABC", "https://pub.example/1.pdf")
    assert (c.published_date, c.venue, c.cited_by_count, c.is_oa) == ("2023-04-05", "Nature", 7, True)
    assert "abstract_inverted_index" not in c.raw


async def test_openalex_without_doi_links_to_the_publisher(answer):
    (c,) = await answer("academic_openalex", {"results": [
        {**WORK, "doi": None, "abstract_inverted_index": None}]})
    assert c.url == "https://pub.example/1" and c.abstract is None


def test_snowballed_works_are_mapped_the_same_way():
    c = snowball._map_work(WORK)
    assert c.provider == "openalex-snowball" and c.abstract.startswith("Cells age")


async def test_semantic_scholar(answer):
    (c,) = await answer("academic_semanticscholar", {"data": [{
        "title": "T", "abstract": "Abs", "year": 2021, "publicationDate": "2021-03-02",
        "authors": [{"name": "A B"}], "venue": "", "journal": {"name": "Cell"}, "citationCount": 3,
        "externalIds": {"DOI": "10.1234/x"}, "isOpenAccess": True, "openAccessPdf": {"url": ""},
        "url": "https://s2.example/1",
    }]})
    assert (c.abstract, c.published_date, c.venue) == ("Abs", "2021-03-02", "Cell")
    assert c.pdf_url is None and c.is_oa and c.cited_by_count == 3


async def test_europepmc(answer):
    (c,) = await answer("academic_europepmc", {"resultList": {"result": [{
        "id": "1", "source": "MED", "title": "T &amp; U.", "abstractText": "<h4>Aim</h4>To <b>test</b>",
        "firstPublicationDate": "2022-06-07", "pubYear": "2022", "authorString": "A B, C D",
        "journalInfo": {"journal": {"title": "BMJ"}}, "citedByCount": 4, "isOpenAccess": "Y",
    }]}})
    assert c.abstract == "Aim To test" and c.title.startswith("T & U")
    assert c.published_date == "2022-06-07" and c.url == "https://europepmc.org/abstract/MED/1"


async def test_crossref(answer):
    (c,) = await answer("academic_crossref", {"message": {"items": [{
        "DOI": "10.1234/x", "title": ["Risk &amp; reward"], "subtitle": ["a trial"], "type": "posted-content",
        "author": [{"given": "A", "family": "B"}, {"name": "WHO Group"}],
        "container-title": ["Health &amp; Care"], "issued": {"date-parts": [[2020, 5]]},
        "abstract": "<jats:p>We found p &lt; 0.05.</jats:p>", "is-referenced-by-count": 9,
        "URL": "https://doi.org/10.1234/x",
        "link": [{"URL": "https://p.example/x.xml", "content-type": "text/xml"},
                 {"URL": "https://p.example/x.pdf", "content-type": "application/pdf"}],
    }]}})
    assert (c.title, c.venue, c.kind) == ("Risk & reward: a trial", "Health & Care", "preprint")
    assert c.abstract == "We found p < 0.05." and c.pdf_url == "https://p.example/x.pdf"
    assert c.authors == ["A B", "WHO Group"] and c.published_date.startswith("2020")


async def test_doaj(answer):
    (c,) = await answer("academic_doaj", {"results": [{"id": "1", "bibjson": {
        "title": "T", "abstract": "<p>Abs</p>", "year": "2019", "month": "3",
        "journal": {"title": "PLOS"}, "author": [{"name": "A"}],
        "identifier": [{"type": "doi", "id": "10.1234/x"}],
        "link": [{"type": "fulltext", "url": "https://p.example/x"}],
    }}]})
    assert (c.abstract, c.published_date, c.venue, c.doi) == ("Abs", "2019-03", "PLOS", "10.1234/x")


async def test_core(answer, monkeypatch):
    monkeypatch.setenv("CORE_API_KEY", "k")
    (c,) = await answer("academic_core", {"results": [{
        "title": "T", "abstract": "Abs", "fullText": "Body text. " * 60, "yearPublished": 2018,
        "publishedDate": "2018-09-01T00:00:00", "citationCount": 2, "arxivId": "1801.00001",
        "journals": [{"title": "Phys Rev"}], "publisher": "APS", "authors": [{"name": "A"}],
        "downloadUrl": "https://core.example/1.pdf",
    }]})
    assert c.full_text.startswith("Body text.") and "fullText" not in c.raw
    assert (c.published_date, c.venue, c.cited_by_count) == ("2018-09-01", "Phys Rev", 2)
    assert c.arxiv_id == "1801.00001"


ARXIV = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:arxiv="http://arxiv.org/schemas/atom"><entry>
 <id>http://arxiv.org/abs/2101.00001v2</id><title>Deep
  nets</title><summary>We study nets.</summary><published>2021-01-02T00:00:00Z</published>
 <author><name>A B</name></author><arxiv:doi>10.1234/NET</arxiv:doi>
 <arxiv:journal_ref>JMLR 22 (2021)</arxiv:journal_ref>
 <link title="pdf" href="http://arxiv.org/pdf/2101.00001v2" rel="related" type="application/pdf"/>
 </entry></feed>"""


async def test_arxiv(answer):
    (c,) = await answer("academic_arxiv", text=ARXIV)
    assert (c.title, c.abstract, c.published_date[:10]) == ("Deep nets", "We study nets.", "2021-01-02")
    assert (c.venue, c.doi) == ("JMLR 22 (2021)", "10.1234/NET") and c.pdf_url
    # Same identity as the journal version other providers report.
    assert c.canonical_id == "doi:10.1234/net"


PUBMED = """<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>11</PMID><Article>
<Abstract><AbstractText Label="AIM">To <i>test</i>.</AbstractText>
<AbstractText Label="RESULTS">It works.</AbstractText></Abstract></Article></MedlineCitation>
</PubmedArticle><PubmedArticle><MedlineCitation><PMID>12</PMID><Article/></MedlineCitation>
</PubmedArticle></PubmedArticleSet>"""


async def test_pubmed(answer):
    summary = {"uid": "11", "title": "T.", "fulljournalname": "Lancet", "pubdate": "2020 Mar",
               "sortpubdate": "2020/03/04 00:00", "authors": [{"name": "A B"}],
               "articleids": [{"idtype": "doi", "value": "10.1234/p"}, {"idtype": "pmc", "value": "PMC77"}]}
    search = {"esearchresult": {"idlist": ["11"]}}
    (c,) = await answer("academic_pubmed", search, {"result": {"uids": ["11"], "11": summary}}, text=PUBMED)
    assert c.abstract == "Aim: To test.\nResults: It works."
    assert (c.published_date, c.doi, c.raw["pmcid"]) == ("2020-03-04", "10.1234/p", "PMC77")
    # Without abstracts the hits are still there.
    (c,) = await answer("academic_pubmed", search, {"result": {"uids": ["11"], "11": summary}}, text="<oops")
    assert c.abstract is None and c.title


def test_pubmed_abstracts():
    assert list(parse_abstracts(PUBMED)) == ["11"] and parse_abstracts("") == {}


async def test_searxng(answer, monkeypatch):
    monkeypatch.setenv("AWSEARCH_SEARXNG_URL", "http://127.0.0.1:1")
    get_settings.cache_clear()
    (c,) = await answer("web_searxng", {"results": [{
        "title": "T", "url": "https://w.example/1", "content": "Some <b>text</b>",
        "publishedDate": "2024-02-03T10:00:00"}]})
    assert (c.abstract, c.published_date) == ("Some text", "2024-02-03")


async def test_brave(answer, monkeypatch):
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    (c,) = await answer("web_brave", {"web": {"results": [{
        "title": "A <strong>b</strong>", "url": "https://w.example/1", "description": "One &amp; two",
        "extra_snippets": ["Three"], "page_age": "2024-02-03T10:00:00"}]}})
    assert (c.title, c.abstract, c.published_date) == ("A b", "One & two\nThree", "2024-02-03")


async def test_tavily(answer, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "k")

    class _Client:
        async def post(self, url, json):
            request = httpx.Request("POST", url)
            return httpx.Response(200, request=request, json={"results": [
                {"title": "T", "url": "https://w.example/1", "content": "Text",
                 "published_date": "Sat, 03 Feb 2024 10:00:00 GMT"}]})

    async def _client():
        return _Client()

    monkeypatch.setattr(module("web_tavily"), "get_client", _client)
    (c,) = await answer("web_tavily")
    assert (c.abstract, c.published_date) == ("Text", "2024-02-03")


async def test_duckduckgo(answer, monkeypatch):
    rows = [{"title": "T", "href": "https://w.example/1", "body": "Text"}, {"title": "no link"}]
    monkeypatch.setattr(
        module("web_duckduckgo").DuckDuckGoProvider, "_search_sync", staticmethod(lambda q, n: rows))
    (c,) = await answer("web_duckduckgo")
    assert (c.title, c.url, c.abstract) == ("T", "https://w.example/1", "Text")


@pytest.mark.parametrize("value, expected", [
    ("2024-02-03T10:00:00Z", "2024-02-03"), ("2024/02/03 00:00", "2024-02-03"), (2024, "2024"),
    ("2024-02", "2024-02"), ("Mar 2024", None), ("", None), (None, None), ("20240203", None),
])
def test_iso_date(value, expected):
    assert base.iso_date(value) == expected


def test_plain_text():
    assert base.plain_text("&lt;p&gt;a &amp;amp; b&lt;/p&gt;") == "a &amp; b"
    assert base.plain_text("p < 0.05 and x > 3") == "p < 0.05 and x > 3"
    assert base.plain_text("") is None and base.plain_text(None) is None


async def test_arxiv_applies_the_period_to_every_word(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    from advanced_web_search.sources import academic_arxiv
    from advanced_web_search.sources.scope import Scope

    asked = []

    async def _fetch(url, **_):
        asked.append(parse_qs(urlsplit(url).query)["search_query"][0])

    monkeypatch.setattr(academic_arxiv, "fetch_text", _fetch)
    provider = next(v for v in vars(academic_arxiv).values()
                    if isinstance(v, type) and v.__module__ == academic_arxiv.__name__)()
    await provider.search("four day week", scope=Scope.of({"since": "2024-01-01"}))
    await provider.search("four day week")
    assert asked[0].startswith("(all:four day week) AND submittedDate:[20240101")
    assert asked[1] == "all:four day week"
